"""Generic preloader manager. No application dependencies."""
import importlib.metadata
import importlib.util
import os


class PreloaderEntry:
    """One preloader and its state.

    Args:
        name: Name of the preloader.
        runner: Function that runs it.

    Attributes:
        status: "pending", "running", "ok" or "error".
        error: The exception, if it failed.
    """

    def __init__(self, name, runner):
        self.name = name
        self.runner = runner
        self.status = "pending"
        self.error = None


class PreloaderManager:
    """Finds and runs the tasks that a program does when it starts.

    A preloader is a Python file with the function preload(manager), or an
    entry point of a package.

    Args:
        entry_point_group: Name of the entry points, such as
            "shl.preloaders". Without it entry points are not used.

    Attributes:
        preloaders: The preloaders that have been found.
        loaded: Names of those that succeeded.
        errors: Names and exceptions of those that failed.
        registry: Values that the preloaders have registered.
    """

    def __init__(self, entry_point_group=None):
        self.entry_point_group = entry_point_group
        self.preloaders = []
        self.loaded = []
        self.errors = []
        self.registry = {}

    # ---------- Discovery ----------
    def discover_from_directory(self, directory):
        """Add the Python files of a directory. Names that start with _ are skipped."""
        if not os.path.isdir(directory):
            return
        for filename in sorted(os.listdir(directory)):
            if filename.startswith("_") or not filename.endswith(".py"):
                continue
            name = filename[:-3]
            path = os.path.join(directory, filename)
            self.preloaders.append(
                PreloaderEntry(name, self._make_file_runner(name, path))
            )

    def discover_from_entry_points(self):
        """Add the entry points of the group."""
        if not self.entry_point_group:
            return
        eps = importlib.metadata.entry_points(group=self.entry_point_group)
        for ep in eps:
            self.preloaders.append(
                PreloaderEntry(ep.name, self._make_ep_runner(ep))
            )

    @staticmethod
    def _make_file_runner(name, path):
        def runner(manager):
            spec = importlib.util.spec_from_file_location(
                f"shl_preloaders.{name}", path
            )
            if spec is None or spec.loader is None:
                raise ImportError(f"cannot load {path}")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            hook = getattr(module, "preload", None)
            if not callable(hook):
                raise ImportError(f"{path} has no preload(manager) function")
            hook(manager)
        return runner

    @staticmethod
    def _make_ep_runner(ep):
        def runner(manager):
            fn = ep.load()
            fn(manager)
        return runner

    # ---------- Execution ----------
    def __len__(self):
        return len(self.preloaders)

    def __iter__(self):
        return iter(self.preloaders)

    def run_one(self, index):
        """Run one preloader and return its PreloaderEntry. Exceptions are saved."""
        entry = self.preloaders[index]
        entry.status = "running"
        try:
            entry.runner(self)
            entry.status = "ok"
            self.loaded.append(entry.name)
        except Exception as exc:
            entry.status = "error"
            entry.error = exc
            self.errors.append((entry.name, exc))
        return entry

    def run_all(self):
        """Run all the preloaders in order."""
        for i in range(len(self)):
            self.run_one(i)

    # ---------- Registry ----------
    def register(self, key, value):
        """Save a value that the program can use later."""
        self.registry[key] = value

    def get(self, key, default=None):
        """Return a registered value."""
        return self.registry.get(key, default)

    def summary(self):
        """Return the names of the loaded ones, the errors and the registered keys."""
        return {
            "loaded": list(self.loaded),
            "errors": [(n, str(e)) for n, e in self.errors],
            "registry_keys": list(self.registry),
        }
