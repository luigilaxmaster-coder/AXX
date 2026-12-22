"""Safe arithmetic expression evaluator.

No eval/exec/compile/ast.literal_eval; only the Python standard library.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


class CalcError(Exception):
    """Exception raised for errors in the calculator.

    Attributes:
        position: 0-based character index in the original text where the
            error was detected.
    """

    def __init__(self, message: str, position: int) -> None:
        super().__init__(message)
        self.position = position

    def __str__(self) -> str:
        return f"{self.args[0]} at position {self.position}"


# ---------------------------------------------------------------------------
# AST nodes
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Num:
    value: float
    position: int


@dataclass(frozen=True)
class Var:
    name: str
    position: int


@dataclass(frozen=True)
class Unary:
    op: str  # '+' or '-'
    operand: "Node"
    position: int


@dataclass(frozen=True)
class Binary:
    op: str  # '+', '-', '*', '/', '^'
    left: "Node"
    right: "Node"
    position: int


@dataclass(frozen=True)
class Call:
    name: str
    args: list["Node"] = field(default_factory=list)
    position: int = 0


Node = Num | Var | Unary | Binary | Call


# ---------------------------------------------------------------------------
# Lexer
# ---------------------------------------------------------------------------

EOF = "EOF"
NUMBER = "NUMBER"
IDENT = "IDENT"
OP = "OP"
LPAREN = "LPAREN"
RPAREN = "RPAREN"
COMMA = "COMMA"


@dataclass(frozen=True)
class Token:
    type: str
    value: Any
    position: int


class Lexer:
    def __init__(self, text: str) -> None:
        self.text = text
        self.n = len(text)
        self.pos = 0

    def _peek(self) -> str:
        if self.pos >= self.n:
            return ""
        return self.text[self.pos]

    def _advance(self) -> str:
        ch = self._peek()
        self.pos += 1
        return ch

    def _skip_spaces(self) -> None:
        while self.pos < self.n and self.text[self.pos].isspace():
            self.pos += 1

    def _read_number(self, start: int) -> Token:
        i = self.pos
        has_digits_before = False
        while i < self.n and self.text[i] in "0123456789":
            has_digits_before = True
            i += 1

        has_dot = False
        has_digits_after = False
        if i < self.n and self.text[i] == ".":
            has_dot = True
            i += 1
            while i < self.n and self.text[i] in "0123456789":
                has_digits_after = True
                i += 1

        # A lone '.' is not a number.
        if not has_digits_before and not has_digits_after:
            raise CalcError("número inválido", start)

        self.pos = i
        value = float(self.text[start:self.pos])
        if not math.isfinite(value):
            raise CalcError("número fuera de rango", start)
        return Token(NUMBER, value, start)

    def _read_ident(self, start: int) -> Token:
        i = self.pos
        while i < self.n and (self.text[i].isalnum() or self.text[i] == "_"):
            i += 1
        self.pos = i
        name = self.text[start:self.pos]
        return Token(IDENT, name, start)

    def next_token(self) -> Token:
        self._skip_spaces()
        if self.pos >= self.n:
            return Token(EOF, None, self.n)

        start = self.pos
        ch = self.text[start]

        if ch in "0123456789" or ch == ".":
            return self._read_number(start)

        if ch.isascii() and (ch.isalpha() or ch == "_"):
            return self._read_ident(start)

        if ch in "+-*/^":
            self.pos += 1
            return Token(OP, ch, start)

        if ch == "(":
            self.pos += 1
            return Token(LPAREN, "(", start)

        if ch == ")":
            self.pos += 1
            return Token(RPAREN, ")", start)

        if ch == ",":
            self.pos += 1
            return Token(COMMA, ",", start)

        raise CalcError("carácter inválido", start)


# ---------------------------------------------------------------------------
# Parser (recursive descent, Pratt-style precedence)
# ---------------------------------------------------------------------------

MAX_DEPTH = 60


class Parser:
    def __init__(self, lexer: Lexer) -> None:
        self.lexer = lexer
        self.current = lexer.next_token()
        self.depth = 0

    def _check_depth(self, pos: int) -> None:
        if self.depth > MAX_DEPTH:
            raise CalcError("expresión demasiado profunda", pos)

    def _advance(self) -> Token:
        tok = self.current
        self.current = self.lexer.next_token()
        return tok

    def _expect_rparen(self, lparen_pos: int) -> Token:
        """Consume a right paren; on failure report the matching '(' position."""
        if self.current.type != RPAREN:
            raise CalcError("paréntesis sin cerrar", lparen_pos)
        return self._advance()

    def parse(self) -> Node:
        node = self._parse_expr()
        if self.current.type != EOF:
            if self.current.type == RPAREN:
                raise CalcError("paréntesis de cierre sobrante", self.current.position)
            raise CalcError("token inesperado", self.current.position)
        return node

    def _parse_expr(self) -> Node:
        self.depth += 1
        self._check_depth(self.current.position)
        try:
            node = self._parse_term()
            while self.current.type == OP and self.current.value in ("+", "-"):
                op_pos = self.current.position
                op = self._advance().value
                right = self._parse_term()
                node = Binary(op, node, right, op_pos)
            return node
        finally:
            self.depth -= 1

    def _parse_term(self) -> Node:
        self.depth += 1
        self._check_depth(self.current.position)
        try:
            node = self._parse_unary()
            while self.current.type == OP and self.current.value in ("*", "/"):
                op_pos = self.current.position
                op = self._advance().value
                right = self._parse_unary()
                node = Binary(op, node, right, op_pos)
            return node
        finally:
            self.depth -= 1

    def _parse_unary(self) -> Node:
        self.depth += 1
        self._check_depth(self.current.position)
        try:
            if self.current.type == OP and self.current.value in ("+", "-"):
                op_pos = self.current.position
                op = self._advance().value
                operand = self._parse_unary()
                return Unary(op, operand, op_pos)
            return self._parse_power()
        finally:
            self.depth -= 1

    def _parse_power(self) -> Node:
        node = self._parse_primary()
        if self.current.type == OP and self.current.value == "^":
            op_pos = self.current.position
            self._advance()  # consume '^'
            right = self._parse_unary()  # right-associative
            node = Binary("^", node, right, op_pos)
        return node

    def _parse_primary(self) -> Node:
        self.depth += 1
        self._check_depth(self.current.position)
        try:
            tok = self.current

            if tok.type == NUMBER:
                self._advance()
                return Num(tok.value, tok.position)

            if tok.type == IDENT:
                name = tok.value
                ident_pos = tok.position
                self._advance()
                if self.current.type == LPAREN:
                    lparen_pos = self.current.position
                    self._advance()  # consume '('
                    args = self._parse_args(lparen_pos)
                    self._expect_rparen(lparen_pos)
                    return Call(name, args, ident_pos)
                return Var(name, ident_pos)

            if tok.type == LPAREN:
                lparen_pos = tok.position
                self._advance()  # consume '('
                node = self._parse_expr()
                self._expect_rparen(lparen_pos)
                return node

            if tok.type == RPAREN:
                raise CalcError("paréntesis de cierre sobrante", tok.position)

            if tok.type == EOF:
                raise CalcError("falta operando", self.lexer.n)

            raise CalcError("falta operando", tok.position)
        finally:
            self.depth -= 1

    def _parse_args(self, lparen_pos: int) -> list[Node]:
        args: list[Node] = []
        if self.current.type == RPAREN:
            return args
        while True:
            args.append(self._parse_expr())
            if self.current.type == COMMA:
                self._advance()
                if self.current.type == RPAREN:
                    # Trailing comma: treat as missing operand after comma.
                    raise CalcError("falta operando", self.current.position)
                continue
            break
        return args


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------

def _eval(node: Node, variables: dict[str, float]) -> float:
    if isinstance(node, Num):
        return float(node.value)

    if isinstance(node, Var):
        try:
            return float(variables[node.name])
        except KeyError:
            raise CalcError("variable desconocida", node.position)

    if isinstance(node, Unary):
        val = _eval(node.operand, variables)
        if node.op == "-":
            return -val
        return val

    if isinstance(node, Binary):
        left = _eval(node.left, variables)
        right = _eval(node.right, variables)
        try:
            if node.op == "+":
                result = left + right
            elif node.op == "-":
                result = left - right
            elif node.op == "*":
                result = left * right
            elif node.op == "/":
                if right == 0.0:
                    raise CalcError("división entre cero", node.position)
                result = left / right
            elif node.op == "^":
                result = left ** right
                if isinstance(result, complex):
                    raise CalcError("resultado complejo no permitido", node.position)
            else:
                raise CalcError("operador desconocido", node.position)

            if not math.isfinite(result):
                raise CalcError("resultado fuera de rango", node.position)
            return float(result)
        except CalcError:
            raise
        except OverflowError:
            raise CalcError("resultado fuera de rango", node.position)
        except Exception as exc:
            raise CalcError(f"error de evaluación: {exc}", node.position)

    if isinstance(node, Call):
        name = node.name
        if name not in ("sqrt", "abs", "min", "max"):
            raise CalcError("función desconocida", node.position)

        if name in ("sqrt", "abs") and len(node.args) != 1:
            raise CalcError("número de argumentos incorrecto", node.position)

        if name in ("min", "max") and len(node.args) == 0:
            raise CalcError("número de argumentos incorrecto", node.position)

        try:
            values = [_eval(arg, variables) for arg in node.args]
        except CalcError:
            raise
        except Exception as exc:
            raise CalcError(f"error de evaluación: {exc}", node.position)

        try:
            if name == "sqrt":
                result = math.sqrt(values[0])
            elif name == "abs":
                result = abs(values[0])
            elif name == "min":
                result = min(values)
            else:
                result = max(values)
        except Exception as exc:
            raise CalcError(f"error de evaluación: {exc}", node.position)

        if not math.isfinite(result):
            raise CalcError("resultado fuera de rango", node.position)
        return float(result)

    raise CalcError("nodo desconocido", 0)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def evaluate(text: str, variables: dict | None = None) -> float:
    """Evaluate an arithmetic expression safely.

    Supported features:
      - binary operators: +, -, *, /, ^ (right-associative)
      - unary + and -
      - parentheses
      - decimal numbers
      - named variables
      - functions: sqrt, abs, min, max

    Args:
        text: expression to evaluate.
        variables: optional mapping of variable names to numeric values.

    Returns:
        The result as a float.

    Raises:
        CalcError: on lexical, syntactic or runtime errors. The exception
            carries the character index in the ``position`` attribute.
    """
    if not isinstance(text, str):
        raise CalcError("expresión no textual", 0)

    if text.strip() == "":
        raise CalcError("expresión vacía", 0)

    if variables is not None and not isinstance(variables, dict):
        raise CalcError("mapa de variables inválido", 0)

    vars_dict: dict[str, float] = {}
    if variables is not None:
        for key, value in variables.items():
            if not isinstance(key, str):
                raise CalcError("nombre de variable inválido", 0)
            try:
                converted = float(value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise CalcError(f"valor de variable inválido: {exc}", 0)
            if not math.isfinite(converted):
                raise CalcError("valor de variable inválido", 0)
            vars_dict[key] = converted

    lexer = Lexer(text)
    parser = Parser(lexer)
    try:
        ast_node = parser.parse()
        return _eval(ast_node, vars_dict)
    except RecursionError:
        raise CalcError("expresión demasiado profunda", 0) from None

