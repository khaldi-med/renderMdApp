# C++ Module 05 — Mentor’s Guide: Repetition and Exceptions

Module 05 is a turning point in the 42 C++ track. Until now, you have focused on syntax, memory, inheritance, and polymorphism. **Module 05 teaches you how C++ handles failure safely and how objects collaborate cleanly in a rigid hierarchy.**

Across `ex00` to `ex03`, you build a small system step by step—starting from a single validated object (`Bureaucrat`), moving to object-to-object interaction (`Form`), then to abstract behavior (`AForm` + concrete forms), and finally to dynamic object creation (`Intern`).

---

## Big-Picture Roadmap

| Exercise | Core Theme | Key Takeaway |
| :--- | :--- | :--- |
| **ex00** | Defensive Objects & Exceptions | Protect class invariants with `throw`, `try/catch`, and custom `std::exception` subclasses. |
| **ex01** | Object Collaboration & Coupling | Separate business rules (`Form::beSigned`) from error reporting (`Bureaucrat::signForm`); break circular includes. |
| **ex02** | Abstract Interfaces & Template Method | Enforce preconditions once in a base class (`AForm::execute`) and delegate specialized work to subclasses. |
| **ex03** | The Factory Pattern & Dispatch Tables | Create polymorphic objects dynamically from strings without messy `if/else if` chains. |

---

## Exercise 00: *Mommy, when I grow up, I want to be a bureaucrat!*

### 1. What It Teaches & What You Need to Learn
This exercise teaches **defensive class design**: an object should **never exist in an invalid state**. Instead of silently clamping a bad value or returning an error code like `-1` in C, C++ uses **exceptions** to abort invalid construction or state transitions.

From this exercise, make sure you master:
1. Enforcing **class invariants** (e.g., `1 <= grade <= 150`) inside constructors and mutators.
2. Creating **custom exception classes** that inherit from `std::exception`.
3. Understanding why `const` attributes affect the **Orthodox Canonical Form** (specifically `operator=`).
4. Overloading the stream insertion operator (`<<`) cleanly.

### 2. Concepts & Examples

#### Concept A: Exceptions (`try`, `throw`, `catch`)
In C, functions return error codes (like `NULL` or `-1`), which callers often forget to check. Furthermore, **constructors have no return value**, so they cannot return an error code at all. Exceptions solve this by separating the *normal execution path* from the *error-handling path*.

When `throw` executes:
1. The current function stops immediately.
2. Local stack variables are destroyed in reverse order (**stack unwinding**).
3. Control jumps to the nearest matching `catch` block.

```cpp
#include <iostream>
#include <stdexcept>

int divide(int a, int b) {
    if (b == 0)
        throw std::runtime_error("Division by zero!");
    return a / b;
}

int main() {
    try {
        std::cout << divide(10, 0) << std::endl; // throws here
        std::cout << "This line never runs." << std::endl;
    } catch (const std::exception& e) {
        std::cout << "Caught error: " << e.what() << std::endl;
    }
    return 0;
}
```

> **Mentor Tip:** Always **throw by value** (`throw GradeTooHighException();`) and **catch by const reference** (`catch (const std::exception& e)`). Catching by value causes *object slicing* (losing the derived class’s `what()` override).

#### Concept B: Custom Exceptions & `what() const throw()`
By inheriting from `std::exception`, your nested classes (`Bureaucrat::GradeTooHighException` and `Bureaucrat::GradeTooLowException`) can be caught polymorphically via `catch (const std::exception& e)`.

In **C++98**, `std::exception::what()` has the signature:

```cpp
virtual const char* what() const throw();
```

- The first `const`: the returned C-string cannot be modified.
- The second `const`: calling `what()` does not modify the exception object.
- `throw()`: an **exception specification** promising this function will never throw another exception itself (crucial because throwing while already handling an exception terminates the program).

```cpp
class BankAccount {
public:
    class OverdraftException : public std::exception {
    public:
        virtual const char* what() const throw() {
            return "Insufficient funds for withdrawal";
        }
    };
};
```

#### Concept C: Class Invariants & `const` Members in OCF
An **invariant** is a rule that must always be true for an object throughout its lifetime. For `Bureaucrat`, `name` never changes and `grade` is always between `1` and `150`.

Because `name` is `const std::string`, it **must** be initialized in the constructor’s initializer list, and **cannot** be reassigned in `operator=`:

```cpp
Bureaucrat& Bureaucrat::operator=(const Bureaucrat& other) {
    if (this != &other)
        grade = other.grade; // 'name' is const, so it stays as-is
    return *this;
}
```

#### Concept D: Overloading `operator<<`
To print an object naturally with `std::cout << bob;`, you overload `operator<<` as a **free (non-member) function**, because the left-hand operand is `std::ostream`, not `Bureaucrat`. It returns `std::ostream&` so calls can be chained (`std::cout << a << b;`).

```cpp
std::ostream& operator<<(std::ostream& os, const Bureaucrat& b) {
    os << b.getName() << ", bureaucrat grade " << b.getGrade() << ".";
    return os;
}
```

---

## Exercise 01: *Form up, maggots!*

### 1. What It Teaches & What You Need to Learn
Here you move from a standalone class to **two classes collaborating** (`Bureaucrat` and `Form`). The goal is to learn **separation of responsibilities** and **header dependency management**.

From this exercise, make sure you master:
1. Avoiding **circular header dependencies** with **forward declarations**.
2. Splitting **rule validation / throwing** from **error handling / logging**.
3. Enforcing strict **encapsulation** (all attributes `private`, accessed only through getters and controlled methods).

### 2. Concepts & Examples

#### Concept A: Forward Declarations (Breaking Circular Dependencies)
Look at the relationship:
- `Bureaucrat` needs to know about `Form` (for `signForm(Form&)`).
- `Form` needs to know about `Bureaucrat` (for `beSigned(const Bureaucrat&)`).

If `Bureaucrat.hpp` includes `Form.hpp` AND `Form.hpp` includes `Bureaucrat.hpp`, the preprocessor gets trapped in a cycle and one class ends up undefined when the other is parsed.

**Solution:** In the `.hpp` file, if you only use a class by **reference (`&`) or pointer (`*`)**, use a **forward declaration** (`class Bureaucrat;`), and only `#include` the full header inside the `.cpp` file where you call its methods.

```cpp
// Form.hpp
#ifndef FORM_HPP
#define FORM_HPP

class Bureaucrat; // Forward declaration: compiler only needs to know the type exists

class Form {
public:
    void beSigned(const Bureaucrat& b); // Uses reference -> forward declaration is enough!
};

#endif
```

#### Concept B: Separation of Responsibilities (Throw vs. Catch)
Notice the subtle design difference between `Form::beSigned()` and `Bureaucrat::signForm()`:
- **`Form::beSigned(const Bureaucrat&)`** enforces the **domain rule**: *"Can this bureaucrat sign me?"* If not, it **throws** `Form::GradeTooLowException`. It does not print anything; it protects `Form`’s integrity.
- **`Bureaucrat::signForm(Form&)`** is the **action caller**: it wraps `form.beSigned(*this)` in a `try/catch` block, prints success on normal completion, or catches `std::exception& e` and prints the reason on failure.

```cpp
// Domain layer: enforces rules, throws on violation
void Ticket::validate(int age) {
    if (age < 18)
        throw TooYoungException();
}

// Application / caller layer: handles the outcome for the user
void Person::buyTicket(Ticket& t) {
    try {
        t.validate(this->age);
        std::cout << name << " bought the ticket." << std::endl;
    } catch (const std::exception& e) {
        std::cout << name << " couldn't buy the ticket: " << e.what() << std::endl;
    }
}
```

This is a fundamental software architecture rule: **low-level methods throw; higher-level callers catch and decide how to report or recover.**

---

## Exercise 02: *No, you need form 28B, not 28C...*

### 1. What It Teaches & What You Need to Learn
This is the core OOP exercise of the module. You turn `Form` into an **abstract base class** (`AForm`) and build three concrete classes with completely different side effects (file I/O, randomness, console output).

From this exercise, make sure you master:
1. **Abstract classes** and **pure virtual functions** (`= 0`).
2. Why base classes with virtual methods need a **`virtual` destructor**.
3. The **Template Method Design Pattern** (the "more elegant way" hinted at in `subject.md`).
4. Keeping base attributes **`private`** (not `protected`) and accessing them via getters or base-class methods.

### 2. Concepts & Examples

#### Concept A: Abstract Base Classes & Pure Virtual Functions
An abstract class represents a general concept (`AForm`) that makes no sense to instantiate directly—you can’t have a generic "form" that does nothing, only specific forms (`ShrubberyCreationForm`, etc.).

Adding at least one **pure virtual function** (`= 0`) makes the class abstract so the compiler forbids `AForm f;`:

```cpp
class AShape {
public:
    virtual ~AShape() {}                // Virtual destructor is mandatory for polymorphic bases
    virtual double area() const = 0;    // Pure virtual: every derived class MUST implement this
};
```

**Why `virtual ~AForm()`?**
If you hold a `ShrubberyCreationForm` through an `AForm*` pointer and call `delete ptr;`, a non-virtual destructor only calls `~AForm()`, leaking anything the derived class owns. Making `~AForm()` virtual guarantees `~ShrubberyCreationForm()` runs first, then `~AForm()`.

#### Concept B: The Template Method Pattern
Checking preconditions in every subclass violates **DRY (Don’t Repeat Yourself)**. Instead, `AForm::execute()` uses the **Template Method Pattern**:
1. The base class defines the fixed **skeleton** (`execute()`): check signed status, check executor grade, then delegate.
2. The derived class only implements the **varying step** (`executeAction()`).

```cpp
// Base class: owns the rules and workflow
void AForm::execute(const Bureaucrat& executor) const {
    if (!isSigned)
        throw FormNotSignedException(); // or std::runtime_error
    if (executor.getGrade() > gradeToExecute)
        throw GradeTooLowException();
    executeAction(); // Polymorphic call to derived class!
}

// Derived class: focuses ONLY on its specific behavior
void PresidentialPardonForm::executeAction() const {
    std::cout << target << " has been pardoned by Zaphod Beeblebrox." << std::endl;
}
```

> **Mentor Note for Peer Evaluation:** In `ex02/AForm.cpp`, throwing `std::runtime_error("Form is not signed")` works nicely because `std::runtime_error` inherits from `std::exception`, so `Bureaucrat::executeForm` catches it cleanly. Be ready to explain that during evaluation—some peers expect a custom `AForm::FormNotSignedException` class nested in `AForm` for consistency. Also remember to seed `std::srand(std::time(NULL))` once in `main()` when testing `RobotomyRequestForm`.

---

## Exercise 03: *At least this beats coffee-making*

### 1. What It Teaches & What You Need to Learn
In `ex02`, the caller had to know the exact C++ class name (`new RobotomyRequestForm("Bender")`). In `ex03`, you decouple the caller from concrete classes using the **Factory Pattern**: an `Intern` takes a string name and creates the matching object dynamically.

From this exercise, make sure you master:
1. The **Factory Method Pattern** (returning a base pointer `AForm*` to a heap-allocated derived object).
2. Replacing long `if / else if / else` chains with a **lookup table / dispatch table** (often using **member function pointers** in C++98).
3. Managing **heap ownership** (`new` inside `makeForm` means the caller must `delete` the returned `AForm*`).

### 2. Concepts & Examples

#### Concept A: The Factory Pattern & Polymorphic Return Types
A factory centralizes object creation. The caller only depends on `Intern` and `AForm`, without coupling its logic to every concrete form class:

```cpp
Intern someRandomIntern;
AForm* rrf = someRandomIntern.makeForm("robotomy request", "Bender");
if (rrf) {
    // Use rrf polymorphically through AForm*
    delete rrf; // Caller owns the heap memory and must free it!
}
```

#### Concept B: Dispatch Tables & Member Function Pointers
`subject.md` explicitly warns against messy `if / else if / else` structures. In C++98, a classic clean solution is an **array of member function pointers**:

```cpp
class Intern {
private:
    AForm* createShrubbery(const std::string& target) const {
        return new ShrubberyCreationForm(target);
    }
    AForm* createRobotomy(const std::string& target) const {
        return new RobotomyRequestForm(target);
    }
    AForm* createPardon(const std::string& target) const {
        return new PresidentialPardonForm(target);
    }

public:
    AForm* makeForm(const std::string& name, const std::string& target) const {
        typedef AForm* (Intern::*FormCreator)(const std::string&) const;

        const std::string names[3] = {
            "shrubbery creation",
            "robotomy request",
            "presidential pardon"
        };
        const FormCreator creators[3] = {
            &Intern::createShrubbery,
            &Intern::createRobotomy,
            &Intern::createPardon
        };

        for (int i = 0; i < 3; ++i) {
            if (name == names[i]) {
                std::cout << "Intern creates " << name << std::endl;
                return (this->*creators[i])(target);
            }
        }
        std::cout << "Intern couldn't create " << name << ": unknown form" << std::endl;
        return NULL;
    }
};
```

Notice how `(this->*creators[i])(target)` works: in C++, a non-static member function needs an object (`this`) to be invoked through a pointer.

---

## Pre-Evaluation Checklist

1. **Compiles cleanly with `-Wall -Wextra -Werror -std=c++98`**: Ensure no C++11 features (`nullptr`, `override`, `std::to_string`, `auto`).
2. **No Memory Leaks**: Check `ex03` with `valgrind`—every non-null `AForm*` returned by `Intern::makeForm()` must be `delete`d.
3. **Assignment Operators in Concrete Forms**: Verify in `ex02` whether `operator=` should copy `target` or keep it `const`.
4. **Be Ready to Explain *Why***:
   - Why catch `std::exception` by `const &` instead of by value? *(Avoids slicing and copies.)*
   - Why is `~AForm()` `virtual`? *(Prevents leaks when deleting derived objects via `AForm*`.)*
   - Why is `AForm::execute()` non-virtual while `executeAction()` is pure virtual? *(Template Method Pattern—enforces checks in one place.)*
