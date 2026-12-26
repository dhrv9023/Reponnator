"""Classes and functions in C++, TypeScript, JavaScript and Java, in the forms that used to be missed.  Expected names were written by hand."""

import pytest

from parsing.parser_registry import get_parser_for_language

CPP = """\
namespace n {
template <typename T>
class Stack : public Base<T>, private Other {
 public:
  Stack() : n_(0) {}
  ~Stack() { clear(); }
  void push(const T& v) { data[n_++] = v; }
  T* top() const { return &data[n_-1]; }
  T& ref() { return data[0]; }
  bool operator==(const Stack& o) const { return n_ == o.n_; }
  static int count(int (*cb)(int)) { return cb(1); }
 private:
  void grow() { }
  int n_;
};
struct P { virtual int area() const = 0; private: int hid() { return 2; } };
}
template <typename T> void Stack<T>::clear() { }
int Foo::bar(int x) { struct stat s; return x; }
int* mk(int q) { return 0; }
"""
CPP_NAMES = {"Stack.Stack", "Stack.~Stack", "Stack.push", "Stack.top", "Stack.ref", "Stack.operator==", "Stack.count", "Stack.grow", "P.hid",
             "Stack.clear", "Foo.bar", "mk"}

TS = """\
export abstract class Shape<T> extends Base implements Drawable {
  constructor(private x: number) { super(); }
  abstract area(): number;
  describe(level?: number): string { return "x"; }
  handler = (e: Event) => { return 1; };
}
class Plain { run() {} }
export const Queue = class { take() {} };
interface Wide extends Drawable { w: number }
function* ids() { yield 1; }
exports.go = () => 1;
Shape.prototype.scale = function (by) { return by; };
router.handle = function handle(req) { return req; };
"""


def parse(language, path, source):
    return get_parser_for_language(language, path).parse_file(path, source)


@pytest.mark.parametrize("language, path", [("C++", "stack.hpp"), ("C", "stack.h")])
def test_cpp_methods_inside_a_class_body(language, path):
    r = parse(language, path, CPP)
    assert {f.qualified_name for f in r.functions} == CPP_NAMES and r.language == "C++"
    by_name = {f.qualified_name: f for f in r.functions}
    assert by_name["Stack.push"].start_line == 7 and by_name["Stack.Stack"].is_constructor
    assert by_name["Stack.grow"].is_private and by_name["P.hid"].is_private and not by_name["Stack.push"].is_private
    classes = {c.name: c for c in r.classes}
    assert set(classes) == {"Stack", "P"} and classes["Stack"].base_classes == ["Base", "Other"]                  # "struct stat s" defines nothing
    assert "Stack.push" in classes["Stack"].methods and classes["P"].is_abstract and not classes["Stack"].is_abstract


def test_a_c_header_stays_c():
    r = parse("C", "list.h", "/* class List { is what C++ would say */\n#include <stdio.h>\nstruct list { int n; };\nstatic int size(struct list *l) { return l->n; }\n")
    assert r.language == "C" and [f.name for f in r.functions] == ["size"] and [c.name for c in r.classes] == ["list"]


def test_typescript_classes_and_functions():
    r = parse("TypeScript", "shape.ts", TS)
    assert {f.qualified_name for f in r.functions} == {"Shape.constructor", "Shape.describe", "Shape.handler", "Plain.run", "Queue.take", "ids", "go",
                                                       "Shape.scale", "router.handle"}
    classes = {c.name: c for c in r.classes}
    assert set(classes) == {"Shape", "Plain", "Queue", "Wide"}
    assert classes["Shape"].is_abstract and classes["Shape"].base_classes == ["Base"] and classes["Shape"].implemented_interfaces == ["Drawable"]
    assert classes["Wide"].is_interface and classes["Wide"].base_classes == ["Drawable"]
    describe = next(f for f in r.functions if f.name == "describe")
    assert [(p.name, p.type_annotation) for p in describe.parameters] == [("level", "number")]
    assert not any(f.is_private for f in r.functions)


def test_javascript_class_expression_and_private_method():
    r = parse("JavaScript", "q.js", "const Queue = class extends Base { #grow() {} take() {} };\nconst o = { inner() {} };\n")
    assert [(c.name, c.base_classes) for c in r.classes] == [("Queue", ["Base"])]
    assert {(f.qualified_name, f.is_private) for f in r.functions} == {("Queue.#grow", True), ("Queue.take", False), ("inner", False)}


def test_java_records_and_enums():
    r = parse("Java", "A.java", "public record Point(int x) implements Shape { public Point { check(x); } public int sum() { return x; } }\n"
                                "enum Op { ADD { int apply() { return 1; } }; private int code() { return 1; } Op() {} }\n"
                                "class A extends B { class In { void m() {} } void n() {} }\n")
    assert {f.qualified_name for f in r.functions} == {"Point.Point", "Point.sum", "Op.apply", "Op.code", "Op.Op", "In.m", "A.n"}
    classes = {c.name: c for c in r.classes}
    assert classes["Point"].decorators == ["record"] and classes["Point"].implemented_interfaces == ["Shape"]
    assert classes["Op"].decorators == ["enum"] and classes["A"].base_classes == ["B"]


def test_a_query_is_compiled_once_for_many_functions():
    parser = get_parser_for_language("Python", "m.py")
    parser.parse_file("m.py", "def f():\n    g()\n")
    before = dict(parser._queries)
    parser.parse_file("m.py", "".join(f"def f{i}():\n    g()\n" for i in range(50)))
    assert parser._queries == before and before
