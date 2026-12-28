# Contributing to Self-Healing Localization Library (SHL)

Thank you for your interest in contributing!

SHL aims to become a simple, automatic, and self-maintaining localization library for Python projects.

All contributions — code, documentation, ideas, and bug reports — are welcome.

---

## How to Contribute

### 1. Fork the Repository

Create your own fork and clone it locally:

```bash
git clone https://codeberg.org/lahtis/Self_Healing_Localization

cd Self_Healing_Localization
```

# Contributing to Self-Healing Localization Library (SHL)

Thank you for your interest in contributing!

SHL aims to become a simple, automatic, and self-maintaining localization library for Python projects.

All contributions — code, documentation, ideas, and bug reports — are welcome.

---

## How to Contribute

### 1. Fork the Repository

Create your own fork and clone it locally:

```bash
git clone https://codeberg.org/lahtis/Self_Healing_Localization

cd Self_Healing_Localization
```

### 2. Create a Feature Branch

Use a descriptive branch name:

```bash
git checkout -b feature/add-feature
```

### 3. Make Your Changes

Follow the existing code style:

* Keep modules small and focused
* Avoid external dependencies
* Maintain the self-healing philosophy
* Write clear, readable code
* Prefer small, composable functions

### 4. Add or Update Tests

Tests should be placed under:

```text
tests/
```

### 5. Run the Test Suite

If tests exist:

```bash
pytest
ruff check .
mypy shl
```

Real services are called only with `--live` or `--live-write`. See
[Testing](docs/en/development/testing.md).

### 6. Submit a Pull Request

Push your branch to Codeberg and open a pull request.

Please:

* Describe what you changed
* Explain why the change is needed
* Reference related issues if applicable
* Include relevant tests when possible

Contributions are reviewed with a focus on clarity, maintainability, and alignment with SHL's design goals.

---

## Reporting Issues

If you find a bug, please open an issue in the Codeberg repository and include:

* A clear description
* Steps to reproduce
* Expected behavior
* Actual behavior
* Python version and operating system
* Relevant logs or stack traces

---

## Coding Standards

* Python 3.8+
* No external dependencies
* Keep modules pure and deterministic
* Prefer small, composable functions
* Document public methods and interfaces

---

## Thank You

Your contributions help SHL grow into a universal, self-maintaining localization library.

We appreciate your time, ideas, and creativity.
