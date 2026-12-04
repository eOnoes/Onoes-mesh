#!/usr/bin/env python3
"""Disposable integration-test helper for Mind catalog bound fixture.

Test child driven by independent Node verifier. Not a production memory API.
Branch: mesh/handoff-library-20261204  Base: 0976657
"""
import sys
import os
import json
import hashlib
import re
from pathlib import Path


def main():
    # ── Isolation gate ──────────────────────────────────────────────
    if not sys.flags.isolated:
        sys.stderr.write('{"kind":"error","code":"fixture_failed"}\n')
        sys.exit(1)

    # ── CLI: exactly one source-dir argument ────────────────────────
    if len(sys.argv) != 2:
        sys.stderr.write('{"kind":"error","code":"fixture_failed"}\n')
        sys.exit(1)

    source_dir = Path(sys.argv[1])
    if not source_dir.is_absolute():
        sys.stderr.write('{"kind":"error","code":"fixture_failed"}\n')
        sys.exit(1)
    if not source_dir.is_dir():
        sys.stderr.write('{"kind":"error","code":"fixture_failed"}\n')
        sys.exit(1)

    required_files = [
        source_dir / 'onoes_mind' / 'recall_http.py',
        source_dir / 'tests' / 'test_handoff_catalog_http.py',
    ]
    for rf in required_files:
        if not rf.is_file():
            sys.stderr.write('{"kind":"error","code":"fixture_failed"}\n')
            sys.exit(1)

    # ── Insert source dir and import fixture ────────────────────────
    sys.path.insert(0, str(source_dir.resolve()))
    try:
        from tests.test_handoff_catalog_http import CatalogHttpFixture
    except Exception:
        sys.stderr.write('{"kind":"error","code":"fixture_failed"}\n')
        sys.exit(1)

    # ── Create and set up fixture ───────────────────────────────────
    fixture = CatalogHttpFixture()
    try:
        fixture.setUp()
    except Exception:
        sys.stderr.write('{"kind":"error","code":"fixture_failed"}\n')
        sys.exit(1)

    # ── Safety: verify fixture path is inside its own temp folder ───
    try:
        fixture_path = Path(fixture.path).resolve()
        temp_folder_resolved = Path(fixture.folder.name).resolve()
        if not fixture_path.is_relative_to(temp_folder_resolved):
            fixture.tearDown()
            sys.stderr.write('{"kind":"error","code":"fixture_failed"}\n')
            sys.exit(1)
    except Exception:
        try:
            fixture.tearDown()
        except Exception:
            pass
        sys.stderr.write('{"kind":"error","code":"fixture_failed"}\n')
        sys.exit(1)

    # ── Save temp folder path for retirement check ──────────────────
    saved_temp_folder = fixture.folder.name

    # ── Seed documents ──────────────────────────────────────────────
    nims_doc = {
        'schema': 'onoes-handoff/v1',
        'project_id': 'onoes-mesh',
        'author': 'nims',
        'prepared_at': '2026-12-04T21:00:00Z',
        'revision': 1,
        'next_action': 'BOUND-FIXTURE-ONE',
        'handoff_id': 'nims/bound-fixture',
    }
    echo_doc = {
        'schema': 'onoes-handoff/v1',
        'project_id': 'onoes-mesh',
        'author': 'echo',
        'prepared_at': '2026-12-04T21:00:00Z',
        'revision': 1,
        'next_action': 'ECHO-FIXTURE',
        'handoff_id': 'echo/bound-fixture',
    }

    try:
        nims_result = fixture.handoff(
            'nims', json.dumps(nims_doc), project='onoes-mesh'
        )
        echo_result = fixture.handoff(
            'echo', json.dumps(echo_doc), project='onoes-mesh'
        )

        # Private operator handoff with PRIVATE-SENTINEL
        private_doc = {
            'schema': 'onoes-handoff/v1',
            'project_id': 'onoes-mesh',
            'author': 'operator',
            'prepared_at': '2026-12-04T21:00:00Z',
            'revision': 1,
            'next_action': 'PRIVATE-SENTINEL',
            'handoff_id': 'operator/private-fixture',
        }
        fixture.handoff(
            'operator', json.dumps(private_doc),
            project='onoes-mesh', shared=False
        )

        # Private echo fact
        fixture.ordinary(
            'echo', 'PRIVATE-ECHO-SENTINEL',
            principal='echo', shared=False
        )

        # Ordinary shared fact
        fixture.ordinary(
            'echo', 'ORDINARY-SENTINEL',
            principal='operator', shared=True
        )

        # Another shared handoff for scope manipulation
        other_doc = {
            'schema': 'onoes-handoff/v1',
            'project_id': 'onoes-mesh',
            'author': 'nims',
            'prepared_at': '2026-12-04T21:00:00Z',
            'revision': 1,
            'next_action': 'OTHER-SCOPE-SENTINEL',
            'handoff_id': 'nims/other-scope-fixture',
        }
        other_result = fixture.handoff(
            'nims', json.dumps(other_doc), project='onoes-mesh'
        )

        # UPDATE scope_id for the other-scope record only
        other_record_id = other_result['record_id']
        with fixture.writer._transaction(immediate=True):
            fixture.writer.db.execute(
                "UPDATE memory_records SET scope_id='project/other/shared'"
                " WHERE record_id=?",
                (other_record_id,),
            )
    except Exception:
        try:
            fixture.tearDown()
        except Exception:
            pass
        sys.stderr.write('{"kind":"error","code":"fixture_failed"}\n')
        sys.exit(1)

    # ── Start server ────────────────────────────────────────────────
    try:
        host, port = fixture.serve()
    except Exception:
        try:
            fixture.tearDown()
        except Exception:
            pass
        sys.stderr.write('{"kind":"error","code":"fixture_failed"}\n')
        sys.exit(1)

    # ── Print ready line ────────────────────────────────────────────
    ready = {
        'kind': 'ready',
        'baseUrl': 'http://127.0.0.1:' + str(port) + '/',
        'token': fixture.token,
        'scope': 'project/onoes-mind/shared',
        'storeId': fixture.store_id,
        'recordIds': {
            'nims': nims_result['record_id'],
            'echo': echo_result['record_id'],
        },
    }
    sys.stdout.write(json.dumps(ready) + '\n')
    sys.stdout.flush()

    # ── State tracking ──────────────────────────────────────────────
    nims_record_id = nims_result['record_id']
    nims_revision_id = nims_result['revision_id']
    correct_done = False
    should_exit_nonzero = False

    # ── Command loop ────────────────────────────────────────────────
    id_pattern = re.compile(r'^[A-Za-z0-9\-_]{1,64}$')
    valid_ops = {'digest', 'correct', 'purge', 'revoke', 'close'}

    try:
        for _ in range(16):
            line = sys.stdin.readline(4097)
            if not line:
                # EOF — clean retirement
                break
            if len(line) > 4096 or not line.endswith('\n'):
                sys.stdout.write(
                    '{"kind":"error","code":"fixture_failed"}\n'
                )
                sys.stdout.flush()
                should_exit_nonzero = True
                break
            line = line.strip()
            if not line:
                sys.stdout.write(
                    '{"kind":"error","code":"fixture_failed"}\n'
                )
                sys.stdout.flush()
                should_exit_nonzero = True
                break

            try:
                cmd = json.loads(line)
            except Exception:
                sys.stdout.write(
                    '{"kind":"error","code":"fixture_failed"}\n'
                )
                sys.stdout.flush()
                should_exit_nonzero = True
                break

            # Validate structure
            if not isinstance(cmd, dict):
                sys.stdout.write(
                    '{"kind":"error","code":"fixture_failed"}\n'
                )
                sys.stdout.flush()
                should_exit_nonzero = True
                break

            if set(cmd.keys()) != {'id', 'op'}:
                sys.stdout.write(
                    '{"kind":"error","code":"fixture_failed"}\n'
                )
                sys.stdout.flush()
                should_exit_nonzero = True
                break

            cmd_id = cmd['id']
            cmd_op = cmd['op']

            if not isinstance(cmd_id, str) or not id_pattern.fullmatch(cmd_id):
                sys.stdout.write(
                    '{"kind":"error","code":"fixture_failed"}\n'
                )
                sys.stdout.flush()
                should_exit_nonzero = True
                break

            if not isinstance(cmd_op, str) or cmd_op not in valid_ops:
                sys.stdout.write(
                    '{"kind":"error","code":"fixture_failed"}\n'
                )
                sys.stdout.flush()
                should_exit_nonzero = True
                break

            # ── Dispatch ────────────────────────────────────────────
            try:
                if cmd_op == 'digest':
                    dump_lines = list(fixture.writer.db.iterdump())
                    dump_text = '\n'.join(dump_lines)
                    digest_hex = hashlib.sha256(
                        dump_text.encode('utf8')
                    ).hexdigest()
                    reply = {
                        'kind': 'reply',
                        'id': cmd_id,
                        'op': cmd_op,
                        'digest': digest_hex,
                    }

                elif cmd_op == 'correct':
                    if correct_done:
                        sys.stdout.write(
                            '{"kind":"error","code":"fixture_failed"}\n'
                        )
                        sys.stdout.flush()
                        should_exit_nonzero = True
                        break
                    correct_done = True

                    corrected_doc = dict(nims_doc)
                    corrected_doc['revision'] = 2
                    corrected_doc['next_action'] = 'BOUND-FIXTURE-TWO'
                    corrected_claim = json.dumps(corrected_doc)

                    with fixture.writer._transaction(immediate=True):
                        db = fixture.writer.db
                        db.execute(
                            "UPDATE memory_revisions"
                            " SET is_current=0 WHERE revision_id=?",
                            (nims_revision_id,),
                        )
                        cursor = db.execute(
                            "INSERT INTO memory_revisions"
                            " (record_id,claim,source_class,observed_at,"
                            "  is_current)"
                            " VALUES (?,?,'agent_handoff',?,1)",
                            (
                                nims_record_id,
                                corrected_claim,
                                '2026-12-04T21:01:00Z',
                            ),
                        )
                        new_revision_id = cursor.lastrowid
                        db.execute(
                            "INSERT INTO provenance_refs"
                            " (record_id,revision_id,evidence_type,"
                            "  locator,content_hash)"
                            " VALUES (?,?,?,?,?)",
                            (
                                nims_record_id,
                                new_revision_id,
                                'fixture',
                                'fixture:corrected',
                                'c' * 64,
                            ),
                        )

                    reply = {
                        'kind': 'reply',
                        'id': cmd_id,
                        'op': cmd_op,
                        'revision_id': new_revision_id,
                    }

                elif cmd_op == 'purge':
                    with fixture.writer._transaction(immediate=True):
                        fixture.writer.db.execute(
                            "UPDATE memory_records SET state='purged'"
                            " WHERE record_id=?",
                            (nims_record_id,),
                        )
                    reply = {
                        'kind': 'reply',
                        'id': cmd_id,
                        'op': cmd_op,
                        'status': 'purged',
                    }

                elif cmd_op == 'revoke':
                    with fixture.writer._transaction(immediate=True):
                        fixture.writer.db.execute(
                            "UPDATE principals"
                            " SET credential_epoch=credential_epoch+1"
                            " WHERE principal_id='mesh-recall'"
                        )
                    reply = {
                        'kind': 'reply',
                        'id': cmd_id,
                        'op': cmd_op,
                        'status': 'revoked',
                    }

                elif cmd_op == 'close':
                    reply = {
                        'kind': 'reply',
                        'id': cmd_id,
                        'op': cmd_op,
                        'status': 'closed',
                    }
                    sys.stdout.write(json.dumps(reply) + '\n')
                    sys.stdout.flush()
                    break

                else:
                    sys.stdout.write(
                        '{"kind":"error","code":"fixture_failed"}\n'
                    )
                    sys.stdout.flush()
                    should_exit_nonzero = True
                    break

            except Exception:
                sys.stdout.write(
                    '{"kind":"error","code":"fixture_failed"}\n'
                )
                sys.stdout.flush()
                should_exit_nonzero = True
                break

            sys.stdout.write(json.dumps(reply) + '\n')
            sys.stdout.flush()

    except Exception:
        sys.stdout.write('{"kind":"error","code":"fixture_failed"}\n')
        sys.stdout.flush()
        should_exit_nonzero = True

    finally:
        # ── Teardown ────────────────────────────────────────────────
        cleanup_ok = True
        try:
            fixture.tearDown()
        except Exception:
            cleanup_ok = False
            should_exit_nonzero = True

        # ── Retirement line ─────────────────────────────────────────
        temp_removed = not os.path.exists(saved_temp_folder)
        if not temp_removed:
            should_exit_nonzero = True
        retired = {
            'kind': 'retired',
            'closed': cleanup_ok,
            'tempRemoved': temp_removed,
        }
        sys.stdout.write(json.dumps(retired) + '\n')
        sys.stdout.flush()

    if should_exit_nonzero:
        sys.exit(1)


if __name__ == '__main__':
    main()
