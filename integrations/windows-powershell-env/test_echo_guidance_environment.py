"""Exercise only the actual runner's selected env AST, never its live code."""
import ast
import copy
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

TREE=ast.parse(Path(os.environ['ECHO_GUIDANCE_RUNNER_SOURCE']).read_text(encoding='utf-8'))

def build_env(parent):
    selected=[]
    for node in TREE.body:
        if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and node.targets[0].id=='env':
            selected.append(copy.deepcopy(node))
        elif isinstance(node,ast.Expr) and isinstance(node.value,ast.Call):
            fn=node.value.func
            if isinstance(fn,ast.Attribute) and isinstance(fn.value,ast.Name) and fn.value.id=='env' and fn.attr=='update':
                selected.append(copy.deepcopy(node))
    if len(selected)!=2:
        raise AssertionError('Expected only the existing env assignment and env.update')
    namespace={'os':SimpleNamespace(environ=parent)}
    exec(compile(ast.Module(body=selected,type_ignores=[]),'<selected-env>','exec'),namespace)
    return namespace['env']

class EnvTests(unittest.TestCase):
    def setUp(self):
        self.parent={'SystemRoot':r'C:\Windows','WINDIR':r'C:\WINDOWS','PATH':r'C:\a b;D:\tools',
                     'TEMP':r'C:\temp a','TMP':r'D:\tmp','COMSPEC':r'C:\Windows\System32\cmd.exe',
                     'PSModulePath':'synthetic-contaminated-module-path','UNRELATED_SECRET':'synthetic-only'}
    def test_module_path_is_not_inherited(self):
        self.assertNotIn('PSModulePath',build_env(self.parent))
    def test_required_values_preserved(self):
        actual=build_env(self.parent)
        for key in ('SystemRoot','WINDIR','PATH','TEMP','TMP','COMSPEC'):
            self.assertEqual(actual[key],self.parent[key])
    def test_unicode_and_spaces_preserved(self):
        self.parent['TEMP']='D:/work space/\u00fcnicode/\u2713'
        self.assertEqual(build_env(self.parent)['TEMP'],self.parent['TEMP'])
    def test_parent_dictionary_unchanged(self):
        snapshot=copy.deepcopy(self.parent)
        build_env(self.parent)
        self.assertEqual(self.parent,snapshot)
    def test_utf8_encoding_is_explicit(self):
        self.assertEqual(build_env(self.parent)['PYTHONIOENCODING'],'utf-8')
    def test_missing_module_path(self):
        del self.parent['PSModulePath']
        self.assertNotIn('PSModulePath',build_env(self.parent))
    def test_empty_parent_environment(self):
        self.assertEqual(build_env({}),{'PYTHONIOENCODING':'utf-8'})
    def test_unrelated_values_are_not_copied(self):
        self.assertNotIn('UNRELATED_SECRET',build_env(self.parent))
    def test_both_powershell_calls_use_selected_env(self):
        for name in ('powershell','swap'):
            functions=[node for node in TREE.body if isinstance(node,ast.FunctionDef)and node.name==name]
            self.assertEqual(len(functions),1)
            calls=[node for node in ast.walk(functions[0])if isinstance(node,ast.Call)
                   and isinstance(node.func,ast.Attribute)and isinstance(node.func.value,ast.Name)
                   and node.func.value.id=='subprocess'and node.func.attr=='run']
            self.assertEqual(len(calls),1)
            values=[kw.value for kw in calls[0].keywords if kw.arg=='env']
            self.assertEqual(len(values),1)
            self.assertIsInstance(values[0],ast.Name)
            self.assertEqual(values[0].id,'env')

if __name__=='__main__':
    unittest.main()
