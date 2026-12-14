import ast
import json
import math
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST


ALLOWED_BINARY_OPS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
    ast.Pow: lambda a, b: a ** b,
    ast.Mod: lambda a, b: a % b,
}

ALLOWED_UNARY_OPS = {
    ast.UAdd: lambda a: +a,
    ast.USub: lambda a: -a,
}

ALLOWED_CONSTANTS = {
    "pi": math.pi,
    "e": math.e,
}

ALLOWED_FUNCS = {
    "sqrt": math.sqrt,
}


def _eval_ast_node(node):
    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body)

    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)

    if isinstance(node, ast.Name) and node.id in ALLOWED_CONSTANTS:
        return float(ALLOWED_CONSTANTS[node.id])

    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ALLOWED_FUNCS:
        if len(node.args) != 1 or node.keywords:
            raise ValueError("Invalid function arguments")
        arg_val = _eval_ast_node(node.args[0])
        if node.func.id == "sqrt" and arg_val < 0:
            raise ValueError("Square root of negative number")
        result = ALLOWED_FUNCS[node.func.id](arg_val)
        if isinstance(result, complex) or math.isnan(result) or math.isinf(result):
            raise OverflowError("Result out of range")
        return float(result)

    if isinstance(node, ast.BinOp) and type(node.op) in ALLOWED_BINARY_OPS:
        left = _eval_ast_node(node.left)
        right = _eval_ast_node(node.right)

        if isinstance(node.op, ast.Div) and right == 0:
            raise ZeroDivisionError("Cannot divide by zero")

        if isinstance(node.op, ast.Pow):
            # Guard against huge exponents freezing or overflowing
            if abs(left) > 1e6 or abs(right) > 1000:
                raise OverflowError("Exponent out of range")

        result = ALLOWED_BINARY_OPS[type(node.op)](left, right)
        if isinstance(result, complex) or math.isnan(result) or math.isinf(result):
            raise OverflowError("Result out of range")
        return float(result)

    if isinstance(node, ast.UnaryOp) and type(node.op) in ALLOWED_UNARY_OPS:
        operand = _eval_ast_node(node.operand)
        return float(ALLOWED_UNARY_OPS[type(node.op)](operand))

    raise ValueError("Invalid expression")


def format_number(value: float) -> str:
    if abs(value) < 1e-12:
        value = 0.0
    rounded = round(value, 10)
    if rounded.is_integer():
        num = int(rounded)
        return f"{num:,}" if abs(num) >= 10000 else str(num)
    text = f"{rounded:.10f}".rstrip("0").rstrip(".")
    parts = text.split(".")
    try:
        int_part = int(parts[0])
        if abs(int_part) >= 10000:
            sign = "-" if int_part < 0 else ""
            parts[0] = f"{sign}{abs(int_part):,}"
    except ValueError:
        pass
    return ".".join(parts)


def safe_calculate(raw_expr: str) -> str:
    if not raw_expr or not raw_expr.strip():
        return "0"

    normalized = (
        raw_expr.replace("×", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .replace("^", "**")
        .replace("π", "pi")
        .strip()
    )

    # Convert sqrt(...) into callable sqrt(...)
    normalized = normalized.replace("√(", "sqrt(")

    # Convert trailing or standalone percentage like "50%" -> "(50/100)"
    while "%" in normalized:
        idx = normalized.index("%")
        left_start = idx - 1
        while left_start >= 0 and (normalized[left_start].isdigit() or normalized[left_start] == "."):
            left_start -= 1
        number_token = normalized[left_start + 1 : idx]
        if not number_token:
            raise ValueError("Invalid percentage")
        replacement = f"({number_token}/100)"
        normalized = normalized[: left_start + 1] + replacement + normalized[idx + 1 :]

    parsed = ast.parse(normalized, mode="eval")
    numeric_result = _eval_ast_node(parsed)
    return format_number(numeric_result)


def index(request):
    return render(request, "index.html")


@require_POST
def evaluate_expression(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
        expression = str(payload.get("expression", ""))
        result = safe_calculate(expression)
        return JsonResponse({"ok": True, "result": result})
    except ZeroDivisionError:
        return JsonResponse({"ok": False, "error": "Cannot divide by zero"}, status=400)
    except OverflowError:
        return JsonResponse({"ok": False, "error": "Number too large"}, status=400)
    except Exception:
        return JsonResponse({"ok": False, "error": "Invalid expression"}, status=400)