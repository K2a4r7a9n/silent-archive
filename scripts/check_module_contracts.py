#!/opt/homebrew/bin/python3.11
"""
Cross-Module AST Contract Checker for The Silent Game Archive
=============================================================
Fast (<0.3s), side-effect-free static check across root-level pipeline modules:
1. Verifies every `from <local_module> import <symbol>` resolves to a defined symbol
   or re-exported import in `<local_module>.py`.
2. Verifies method/attribute calls on instantiated local classes (`obj = LocalClass(...)`
   followed by `obj.method(...)`, or `LocalClass(...).method(...)`) exist on that class
   or its local bases.
"""

import argparse
import ast
import os
import sys
from typing import Dict, List, Optional, Set, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _discover_local_modules(base_dir: str) -> Dict[str, str]:
    mods: Dict[str, str] = {}
    for fn in sorted(os.listdir(base_dir)):
        if not fn.endswith(".py") or fn.startswith("."):
            continue
        fp = os.path.join(base_dir, fn)
        if os.path.isfile(fp):
            mods[os.path.splitext(fn)[0]] = fp
    return mods


def _extract_target_names(target: ast.AST) -> Set[str]:
    names: Set[str] = set()
    if isinstance(target, ast.Name):
        names.add(target.id)
    elif isinstance(target, (ast.Tuple, ast.List)):
        for elt in target.elts:
            names.update(_extract_target_names(elt))
    elif isinstance(target, ast.Starred):
        names.update(_extract_target_names(target.value))
    return names


def _collect_module_symbols(mod_path: str) -> dict:
    """Extracts exported top-level symbols and per-class methods/attributes from AST."""
    with open(mod_path, "r", encoding="utf-8", errors="ignore") as f:
        src = f.read()
    tree = ast.parse(src, filename=mod_path)

    exports: Set[str] = set()
    classes: Dict[str, dict] = {}
    has_star_import = False
    has_dynamic_getattr = False

    def _scan_stmt_for_exports(stmt: ast.AST) -> None:
        nonlocal has_star_import, has_dynamic_getattr
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            exports.add(stmt.name)
            if stmt.name == "__getattr__":
                has_dynamic_getattr = True
        elif isinstance(stmt, ast.ClassDef):
            exports.add(stmt.name)
            cls_attrs: Set[str] = set()
            base_names: List[str] = []
            for b in stmt.bases:
                if isinstance(b, ast.Name):
                    base_names.append(b.id)
                elif isinstance(b, ast.Attribute):
                    base_names.append(b.attr)
            cls_dynamic = False
            for c_stmt in stmt.body:
                if isinstance(c_stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    cls_attrs.add(c_stmt.name)
                    if c_stmt.name in ("__getattr__", "__getattribute__"):
                        cls_dynamic = True
                    # Collect self.<attr> = ... inside methods
                    for sub in ast.walk(c_stmt):
                        if isinstance(sub, ast.Assign):
                            for t in sub.targets:
                                if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                                    cls_attrs.add(t.attr)
                        elif isinstance(sub, ast.AnnAssign):
                            if isinstance(sub.target, ast.Attribute) and isinstance(sub.target.value, ast.Name) and sub.target.value.id == "self":
                                cls_attrs.add(sub.target.attr)
                elif isinstance(c_stmt, ast.Assign):
                    for t in c_stmt.targets:
                        cls_attrs.update(_extract_target_names(t))
                elif isinstance(c_stmt, ast.AnnAssign) and isinstance(c_stmt.target, ast.Name):
                    cls_attrs.add(c_stmt.target.id)
            classes[stmt.name] = {
                "attrs": cls_attrs,
                "bases": base_names,
                "dynamic": cls_dynamic,
            }
        elif isinstance(stmt, ast.Assign):
            for t in stmt.targets:
                exports.update(_extract_target_names(t))
        elif isinstance(stmt, ast.AugAssign):
            exports.update(_extract_target_names(stmt.target))
        elif isinstance(stmt, ast.AnnAssign):
            exports.update(_extract_target_names(stmt.target))
        elif isinstance(stmt, ast.Import):
            for al in stmt.names:
                exports.add(al.asname or al.name.split(".")[0])
        elif isinstance(stmt, ast.ImportFrom):
            for al in stmt.names:
                if al.name == "*":
                    has_star_import = True
                else:
                    exports.add(al.asname or al.name)
        elif isinstance(stmt, (ast.If, ast.Try, ast.With, ast.AsyncWith, ast.For, ast.AsyncFor)):
            for field in ("body", "orelse", "finalbody"):
                for sub_s in getattr(stmt, field, []) or []:
                    _scan_stmt_for_exports(sub_s)
            for h in getattr(stmt, "handlers", []) or []:
                for sub_s in h.body:
                    _scan_stmt_for_exports(sub_s)

    for top_s in tree.body:
        _scan_stmt_for_exports(top_s)

    return {
        "tree": tree,
        "exports": exports,
        "classes": classes,
        "has_star_import": has_star_import,
        "has_dynamic_getattr": has_dynamic_getattr,
    }


def _resolve_class_info(cls_key: str, mod_map: Dict[str, dict]) -> Tuple[Set[str], bool]:
    """Resolves full attribute/method set for `(mod_name, cls_name)` across local inheritance."""
    visited: Set[str] = set()
    attrs: Set[str] = set()
    dynamic = False

    # Build flat local class registry by name for base lookup fallback
    global_cls: Dict[str, dict] = {}
    for mn, mdata in mod_map.items():
        for cn, cdata in mdata["classes"].items():
            global_cls[f"{mn}.{cn}"] = cdata
            global_cls.setdefault(cn, cdata)

    def _walk(key: str) -> None:
        nonlocal dynamic
        if key in visited:
            return
        visited.add(key)
        cdata = global_cls.get(key)
        if not cdata:
            # Unknown/stdlib/external base class (other than object/Exception/RuntimeError) -> don't false-positive
            base_short = key.split(".")[-1]
            if base_short not in ("object", "Exception", "RuntimeError", "ValueError", "dict", "list"):
                dynamic = True
            return
        attrs.update(cdata["attrs"])
        if cdata["dynamic"]:
            dynamic = True
        mod_prefix = key.split(".")[0] if "." in key else ""
        for bname in cdata["bases"]:
            cand_k = f"{mod_prefix}.{bname}" if mod_prefix and f"{mod_prefix}.{bname}" in global_cls else bname
            _walk(cand_k)

    _walk(cls_key)
    return attrs, dynamic


def check_contracts(base_dir: str = BASE_DIR, target_files: Optional[List[str]] = None) -> List[str]:
    """Returns a list of human-readable contract violation strings (`[]` if clean)."""
    local_mods = _discover_local_modules(base_dir)
    mod_index: Dict[str, dict] = {}
    for mod_name, mod_path in local_mods.items():
        try:
            mod_index[mod_name] = _collect_module_symbols(mod_path)
        except SyntaxError as se:
            return [f"{os.path.relpath(mod_path, base_dir)}:{se.lineno or 1} SyntaxError: {se.msg}"]

    if target_files:
        files_to_check = [os.path.abspath(p) for p in target_files if os.path.abspath(p).endswith(".py") and os.path.exists(p)]
    else:
        files_to_check = [local_mods[m] for m in sorted(local_mods.keys())]

    violations: List[str] = []

    for fpath in files_to_check:
        rel_p = os.path.relpath(fpath, base_dir)
        cur_mod = os.path.splitext(os.path.basename(fpath))[0]
        try:
            cur_info = mod_index.get(cur_mod) or _collect_module_symbols(fpath)
        except SyntaxError as se:
            violations.append(f"{rel_p}:{se.lineno or 1} SyntaxError: {se.msg}")
            continue

        tree = cur_info["tree"]

        # Map symbol aliases imported or defined in this file -> (mod_name, cls_name) if class
        local_class_aliases: Dict[str, str] = {}
        for cn in cur_info["classes"]:
            local_class_aliases[cn] = f"{cur_mod}.{cn}"

        # 1. Check `from <local_module> import <symbol>` across entire AST
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                target_mod = node.module.split(".")[0]
                if target_mod in mod_index:
                    t_info = mod_index[target_mod]
                    for alias in node.names:
                        if alias.name == "*":
                            continue
                        as_name = alias.asname or alias.name
                        if alias.name in t_info["classes"]:
                            local_class_aliases[as_name] = f"{target_mod}.{alias.name}"
                        if (
                            alias.name not in t_info["exports"]
                            and not t_info["has_star_import"]
                            and not t_info["has_dynamic_getattr"]
                        ):
                            violations.append(
                                f"{rel_p}:{node.lineno} Broken local import: "
                                f"`from {node.module} import {alias.name}` (not defined in {target_mod}.py)"
                            )

        # 2. Check method calls on instantiated local classes inside each function/module scope
        class _ScopeVisitor(ast.NodeVisitor):
            def __init__(self) -> None:
                self.var_types_stack: List[Dict[str, str]] = [{}]

            def _cur_vars(self) -> Dict[str, str]:
                return self.var_types_stack[-1]

            def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
                self.var_types_stack.append({})
                for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                    if isinstance(arg.annotation, ast.Name) and arg.annotation.id in local_class_aliases:
                        self._cur_vars()[arg.arg] = local_class_aliases[arg.annotation.id]
                self.generic_visit(node)
                self.var_types_stack.pop()

            visit_AsyncFunctionDef = visit_FunctionDef

            def _infer_cls_key(self, expr: ast.AST) -> Optional[str]:
                if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name):
                    return local_class_aliases.get(expr.func.id)
                if isinstance(expr, ast.Name):
                    for scope in reversed(self.var_types_stack):
                        if expr.id in scope:
                            return scope[expr.id]
                return None

            def visit_Assign(self, node: ast.Assign) -> None:
                self.visit(node.value)
                cls_key = self._infer_cls_key(node.value)
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        if cls_key:
                            self._cur_vars()[tgt.id] = cls_key
                        else:
                            self._cur_vars().pop(tgt.id, None)

            def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
                if node.value is not None:
                    self.visit(node.value)
                if isinstance(node.target, ast.Name):
                    cls_key = None
                    if isinstance(node.annotation, ast.Name) and node.annotation.id in local_class_aliases:
                        cls_key = local_class_aliases[node.annotation.id]
                    elif node.value is not None:
                        cls_key = self._infer_cls_key(node.value)
                    if cls_key:
                        self._cur_vars()[node.target.id] = cls_key
                    else:
                        self._cur_vars().pop(node.target.id, None)

            def visit_Call(self, node: ast.Call) -> None:
                if isinstance(node.func, ast.Attribute):
                    cls_key = self._infer_cls_key(node.func.value)
                    if cls_key:
                        attrs, is_dyn = _resolve_class_info(cls_key, mod_index)
                        if not is_dyn and node.func.attr not in attrs:
                            violations.append(
                                f"{rel_p}:{node.lineno} Broken method call: "
                                f"`{cls_key.split('.')[-1]}.{node.func.attr}()` does not exist in {cls_key.split('.')[0]}.py"
                            )
                self.generic_visit(node)

        _ScopeVisitor().visit(tree)

    return violations


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify cross-module imports and class method contracts.")
    parser.add_argument("--file", action="append", default=None, help="Specific .py file(s) to check (default: all root *.py)")
    args = parser.parse_args()

    violations = check_contracts(BASE_DIR, target_files=args.file)
    if violations:
        print(f"Found {len(violations)} module contract violation(s):", file=sys.stderr)
        for v in violations:
            print(f"  - {v}", file=sys.stderr)
        return 1
    checked_lbl = ", ".join(os.path.basename(f) for f in args.file) if args.file else "all root modules"
    print(f"Module contract check passed ({checked_lbl}, 0 violations).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
