"""Safe constant folder. Never executes code. Returns None when unresolved."""
import ast
import operator

_BIN_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub,
    ast.Mult: operator.mul, ast.Div: operator.truediv,
}
_CMP_OPS = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne,
    ast.Lt: operator.lt, ast.LtE: operator.le,
    ast.Gt: operator.gt, ast.GtE: operator.ge,
    ast.Is: operator.is_, ast.IsNot: operator.is_not,
}


def fold(node, env):
    """Evaluate an AST expression against env (dict of name->value).
    Returns the value, or None if it cannot be safely folded."""
    if isinstance(node, ast.Expression):
        return fold(node.body, env)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return env.get(node.id)
    if isinstance(node, ast.List):
        vals = [fold(e, env) for e in node.elts]
        return vals if all(v is not None for v in vals) else None
    if isinstance(node, ast.Tuple):
        vals = [fold(e, env) for e in node.elts]
        return tuple(vals) if all(v is not None for v in vals) else None
    if isinstance(node, ast.Dict):
        ks = [fold(k, env) for k in node.keys]
        vs = [fold(v, env) for v in node.values]
        if any(k is None for k in ks) or any(v is None for v in vs):
            return None
        return dict(zip(ks, vs))
    if isinstance(node, ast.Subscript):
        container = fold(node.value, env)
        key = fold(node.slice, env)
        if container is None or key is None:
            return None
        try:
            return container[key]
        except (KeyError, IndexError, TypeError):
            return None
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left, right = fold(node.left, env), fold(node.right, env)
        if left is None or right is None:
            return None
        try:
            return _BIN_OPS[type(node.op)](left, right)
        except (ZeroDivisionError, TypeError):
            return None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        v = fold(node.operand, env)
        return (not v) if v is not None else None
    if isinstance(node, ast.Compare):
        left = fold(node.left, env)
        if left is None:
            return None
        for op, comp in zip(node.ops, node.comparators):
            right = fold(comp, env)
            if right is None or type(op) not in _CMP_OPS:
                return None
            if not _CMP_OPS[type(op)](left, right):
                return False
            left = right
        return True
    if isinstance(node, ast.BoolOp):
        is_and = isinstance(node.op, ast.And)
        for v in node.values:
            r = fold(v, env)
            if r is None:
                return None
            truthy = bool(r)
            if is_and and not truthy:
                return False
            if (not is_and) and truthy:
                return True
        return is_and
    return None  # Call, Attribute, comprehensions, etc.


def collect_unresolved(node, env):
    """Names referenced in `node` that are not (usefully) bound in env."""
    names = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and env.get(n.id) is None:
            names.add(n.id)
    return sorted(names)
