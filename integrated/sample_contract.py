"""AGC v2.0.0 sample normalization; values copied from pinned utils/file_input.py."""
CROSS_SECTIONS_PB={
    'ttbar':396.87+332.97,
    'single_top_s_chan':2.0268+1.2676,
    'single_top_t_chan':(36.993+22.175)/.252,
    'single_top_tW':37.936+37.906,
    'wjets':61457*.252,
}
LUMINOSITY_INVERSE_PB=3378.


def validate_reference(reference,manifest):
    """Check copied numbers against the exact pinned upstream assignment."""
    import ast
    import hashlib
    import json
    relative='analyses/cms-open-data-ttbar/utils/file_input.py'
    source=(reference/relative).read_bytes()
    expected=json.loads(manifest.read_text())['reference_files_sha256'][relative]
    if hashlib.sha256(source).hexdigest()!=expected:raise ValueError('modified pinned sample normalization source')
    assignment=next(node for node in ast.walk(ast.parse(source)) if isinstance(node,ast.Assign)
        and any(isinstance(target,ast.Name) and target.id=='xsec_info' for target in node.targets))
    allowed=(ast.Expression,ast.Dict,ast.Constant,ast.BinOp,ast.Add,ast.Mult,ast.Div)
    expression=ast.Expression(assignment.value)
    if any(not isinstance(node,allowed) for node in ast.walk(expression)):raise ValueError('unexpected normalization expression')
    values=eval(compile(expression,relative,'eval'),{'__builtins__':{}})
    values.pop('data')
    if values!=CROSS_SECTIONS_PB:raise ValueError('copied sample cross sections differ from pinned source')
    return expected
