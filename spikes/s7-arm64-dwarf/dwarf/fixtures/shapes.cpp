// A small C++ program with the things that make debug information hard: templates, inlining,
// lambdas, exceptions, cold paths split from their function, bit fields, unions, enums.
#include <algorithm>
#include <cstdio>
#include <map>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace geo {
enum class Kind : unsigned char { Circle, Square, Triangle = 7 };
struct Flags { unsigned visible : 1; unsigned layer : 5; int z : 10; };
union Bits { float f; unsigned u; unsigned char bytes[4]; };

class Shape {
public:
    explicit Shape(Kind k) : kind_(k) {}
    virtual ~Shape() = default;
    virtual double area() const = 0;
    Kind kind() const { return kind_; }
protected:
    Kind kind_;
    Flags flags_{1, 3, -2};
};

struct Circle final : Shape {
    double r;
    explicit Circle(double radius) : Shape(Kind::Circle), r(radius) {}
    double area() const override { return 3.141592653589793 * r * r; }
};

struct Square final : Shape {
    double side;
    explicit Square(double s) : Shape(Kind::Square), side(s) {}
    double area() const override { return side * side; }
};

template <typename T, int N> struct Ring {
    T data[N] = {};
    int head = 0;
    void push(const T &v) { data[head++ % N] = v; }
    T sum() const { T s{}; for (const T &v : data) s += v; return s; }
};

static inline __attribute__((always_inline)) int clampi(int v, int lo, int hi) {
    int out = v < lo ? lo : v;
    return out > hi ? hi : out;
}

__attribute__((cold, noinline)) static void fail(const char *what, int code) {
    std::string message = std::string(what) + ": " + std::to_string(code);
    throw std::runtime_error(message);
}

int checked(int v) {
    if (__builtin_expect(v < 0, 0)) fail("negative", v);
    return clampi(v, 0, 1000);
}
} // namespace geo

typedef int (*reducer)(int, int);
static int add(int a, int b) { return a + b; }
thread_local int calls_on_this_thread = 0;
extern const double table[3][4] = {{1, 2, 3, 4}, {5, 6, 7, 8}, {9, 10, 11, 12}};

int main(int argc, char **argv) {
    static int runs = 0;
    std::vector<std::unique_ptr<geo::Shape>> shapes;
    for (int i = 0; i < argc + 3; i++) {
        if (i % 2) shapes.push_back(std::make_unique<geo::Circle>(i));
        else shapes.push_back(std::make_unique<geo::Square>(i + 0.5));
    }
    std::sort(shapes.begin(), shapes.end(), [](const auto &a, const auto &b) { return a->area() < b->area(); });
    geo::Ring<double, 8> ring;
    std::map<std::string, int> seen;
    for (const auto &s : shapes) {
        const double a = s->area();
        ring.push(a);
        seen[std::to_string(static_cast<int>(s->kind()))] += static_cast<int>(a);
    }
    geo::Bits bits{};
    bits.f = static_cast<float>(ring.sum());
    reducer op = add;
    int total = 0;
    try {
        for (const auto &[key, value] : seen) total = op(total, geo::checked(value + static_cast<int>(bits.bytes[1])));
    } catch (const std::runtime_error &e) {
        std::puts(e.what());
    }
    calls_on_this_thread++;
    std::printf("%d %d %g %s\n", total, ++runs, table[argc % 3][1], argc > 1 ? argv[1] : "-");
    return 0;
}
