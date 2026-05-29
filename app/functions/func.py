import re
import operator
import ast
import datetime
import requests # type: ignore
import os
from functools import wraps

# Flask imports removed for FastAPI compatibility
# Define a dictionary of supported operators
operators = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.BitXor: operator.xor,
    ast.USub: operator.neg
}


class SafeEvaluator(ast.NodeVisitor):
    def visit(self, node):
        if isinstance(node, ast.BinOp):  # Binary operation (e.g., 2 + 3)
            left = self.visit(node.left)
            right = self.visit(node.right)
            return operators[type(node.op)](left, right)
        elif isinstance(node, ast.Num):  # Number node
            return node.n
        elif isinstance(node, ast.Expression):  # Expression node
            return self.visit(node.body)
        elif isinstance(node, ast.UnaryOp):  # Unary operation (e.g., -3)
            operand = self.visit(node.operand)
            return operators[type(node.op)](operand)
        else:
            raise TypeError(f"Unsupported node type: {type(node)}")


def evaluate_formula(formula, data):
    # Substitute the placeholders in the formula with the corresponding values from the data dictionary
    try:
        formatted_formula = formula.format(**data)
    except KeyError as e:
        return f"Missing key in data dictionary: {e}"
    except Exception as e:
        return f"Error formatting formula: {e}"

    try:
        # Parse the formatted string into an AST
        tree = ast.parse(formatted_formula, mode='eval')
    except SyntaxError as e:
        return f"Syntax error in formula: {e}"
    except Exception as e:
        return f"Error parsing formula: {e}"

    try:
        # Evaluate the AST
        evaluator = SafeEvaluator()
        result = evaluator.visit(tree)
    except TypeError as e:
        return f"Type error during evaluation: {e}"
    except ZeroDivisionError as e:
        return f"Division by zero error: {e}"
    except Exception as e:
        return f"Error during evaluation: {e}"

    return result

def convert_datetime(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()
    raise TypeError("Type not serializable")

def evaluator(haystack, needle):

    if needle is None:
        return False
    if type(haystack) is int:
        return needle == haystack
    if 'minutes' in haystack:
        # time - minutes range
        match = re.match(r'minutes\((\d+), (\d+)\)', haystack)
        if match:
            hours, minutes = map(int, needle.replace(' ', '').split(':'))
            total_minutes = hours * 60 + minutes
            return total_minutes in list(range(int(match.group(1)), int(match.group(2)) + 1))
        else:
            return False
    elif ',' in haystack:
        # multiple values
        haystack_array = [process_value(x) for x in haystack.split(',')]
        return needle in haystack_array
    elif '-' in haystack:
        # number range
        tmp = haystack.split('-')
        return needle in list(range(int(tmp[0]), int(tmp[1]) + 1))
    else:
        # default the value inside array
        return needle == haystack

def verify_sanctum_token(token: str):
    """Verify Sanctum token with Laravel API"""
    if not token or not token.startswith('Bearer '):
        return False
    
    token = token.split(' ')[1]  # Extract token without 'Bearer '
    response = requests.get(
        os.getenv('APP_HOST_API') + 'user',  # Replace with your Laravel API endpoint
        headers={'Authorization': f'Bearer {token}', 'Accept': 'application/json', 'Content-Type': 'application/json'}
    )

    return response.status_code == 200
