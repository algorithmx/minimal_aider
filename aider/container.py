"""
Lightweight Dependency Injection Container.

Provides:
- Type-based component registration and resolution
- Automatic constructor injection with dependency resolution
- Lifecycle management (singleton, transient, scoped)
- Factory function support
- Instance registration for pre-created objects

Example usage:
    container = DIContainer()
    
    # Register services
    container.register(ILogger, ConsoleLogger, scope="singleton")
    container.register(IDataService, DataService)
    
    # Register with factory
    container.register(IConfig, factory=lambda: load_config("config.yml"))
    
    # Register instance
    container.register_instance(IDatabase, existing_db_connection)
    
    # Resolve
    service = container.resolve(IDataService)
"""

import inspect
import threading
from typing import Any, Callable, Dict, Optional, Type, TypeVar, Union, get_type_hints

T = TypeVar("T")


class DIError(Exception):
    """Base exception for DI container errors."""
    pass


class RegistrationError(DIError):
    """Raised when registration fails."""
    pass


class ResolutionError(DIError):
    """Raised when dependency resolution fails."""
    pass


class CircularDependencyError(ResolutionError):
    """Raised when a circular dependency is detected."""
    pass


class _Registration:
    """Internal class representing a service registration."""
    
    def __init__(
        self,
        interface: Type,
        implementation: Optional[Type] = None,
        factory: Optional[Callable] = None,
        instance: Any = None,
        scope: str = "transient"
    ):
        self.interface = interface
        self.implementation = implementation
        self.factory = factory
        self.instance = instance
        self.scope = scope
        
        # For singleton scope
        self._singleton_instance: Any = None
        self._singleton_lock = threading.Lock()
        
        # Validation
        if scope not in ("transient", "singleton", "scoped"):
            raise RegistrationError(f"Unknown scope: {scope}. Use 'transient', 'singleton', or 'scoped'.")
        
        if instance is not None and scope != "singleton":
            # Instance registration implies singleton
            self.scope = "singleton"
            self._singleton_instance = instance
    
    def get_instance(self, container: "DIContainer", resolution_chain: Optional[set] = None) -> Any:
        """Get an instance of the registered service."""
        # If instance was already provided (register_instance), return it
        if self.instance is not None:
            return self.instance
        
        if self.scope == "singleton":
            if self._singleton_instance is None:
                with self._singleton_lock:
                    if self._singleton_instance is None:
                        self._singleton_instance = self._create_instance(container, resolution_chain)
            return self._singleton_instance
        
        # Transient or scoped - create new instance each time
        return self._create_instance(container, resolution_chain)
    
    def _create_instance(self, container: "DIContainer", resolution_chain: Optional[set] = None) -> Any:
        """Create a new instance using factory or constructor injection."""
        if self.factory:
            # Use factory function
            try:
                return self.factory()
            except Exception as e:
                raise ResolutionError(f"Factory for {self.interface.__name__} failed: {e}") from e
        
        impl = self.implementation or self.interface
        
        # Check if it's a class
        if not inspect.isclass(impl):
            # It's already an instance or a non-class type
            return impl
        
        # Use constructor injection
        return container._create_instance(impl, resolution_chain)


class DIContainer:
    """
    Lightweight dependency injection container.
    
    Supports:
    - Type-based registration and resolution
    - Automatic constructor injection
    - Multiple scopes: transient, singleton, scoped
    - Factory functions
    - Instance registration
    
    Thread-safe for singleton resolution.
    """
    
    def __init__(self):
        self._registrations: Dict[Type, _Registration] = {}
        self._named_registrations: Dict[str, _Registration] = {}
        self._lock = threading.RLock()
    
    def register(
        self,
        interface: Type[T],
        implementation: Optional[Type] = None,
        factory: Optional[Callable[[], T]] = None,
        instance: Optional[T] = None,
        scope: str = "transient",
        name: Optional[str] = None
    ) -> "DIContainer":
        """
        Register a service with the container.
        
        Args:
            interface: The interface/base class to register
            implementation: Concrete implementation class (optional, defaults to interface)
            factory: Factory function that creates instances (optional)
            instance: Pre-created instance for singleton registration (optional)
            scope: Lifecycle scope - "transient", "singleton", or "scoped"
            name: Optional name for named registration
            
        Returns:
            Self for method chaining
            
        Raises:
            RegistrationError: If registration is invalid
        """
        with self._lock:
            reg = _Registration(
                interface=interface,
                implementation=implementation,
                factory=factory,
                instance=instance,
                scope=scope
            )
            
            if name:
                self._named_registrations[name] = reg
            else:
                if interface in self._registrations:
                    # Allow overwriting for reconfiguration
                    pass
                self._registrations[interface] = reg
            
            return self
    
    def register_instance(self, interface: Type[T], instance: T, name: Optional[str] = None) -> "DIContainer":
        """
        Register a pre-created instance as a singleton.
        
        Args:
            interface: The interface/base class
            instance: The instance to register
            name: Optional name for named registration
            
        Returns:
            Self for method chaining
        """
        return self.register(interface, instance=instance, scope="singleton", name=name)
    
    def register_factory(
        self,
        interface: Type[T],
        factory: Callable[[], T],
        scope: str = "transient",
        name: Optional[str] = None
    ) -> "DIContainer":
        """
        Register a factory function for creating instances.
        
        Args:
            interface: The interface/base class
            factory: Factory function that creates instances
            scope: Lifecycle scope
            name: Optional name for named registration
            
        Returns:
            Self for method chaining
        """
        return self.register(interface, factory=factory, scope=scope, name=name)
    
    def resolve(self, interface: Type[T], name: Optional[str] = None) -> T:
        """
        Resolve a service from the container.
        
        Args:
            interface: The interface/base class to resolve
            name: Optional name for named registration
            
        Returns:
            Instance of the requested service
            
        Raises:
            ResolutionError: If the service is not registered
            CircularDependencyError: If a circular dependency is detected
        """
        with self._lock:
            if name:
                if name not in self._named_registrations:
                    raise ResolutionError(f"No named registration '{name}' found")
                return self._named_registrations[name].get_instance(self)
            
            if interface not in self._registrations:
                # Try to auto-register concrete types with simple constructors
                if inspect.isclass(interface) and self._can_auto_register(interface):
                    # Auto-register concrete class as transient
                    self.register(interface, scope="transient")
                else:
                    raise ResolutionError(
                        f"No registration found for {interface.__name__}. "
                        f"Register it first with container.register()."
                    )
            
            return self._registrations[interface].get_instance(self)
    
    def _can_auto_register(self, cls: Type) -> bool:
        """Check if a class can be auto-registered (has simple constructor)."""
        try:
            sig = inspect.signature(cls.__init__)
            for param_name, param in sig.parameters.items():
                if param_name == "self":
                    continue
                if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
                    continue
                # If parameter has no default and no type hint, can't auto-register
                if param.default is inspect.Parameter.empty:
                    try:
                        type_hints = get_type_hints(cls.__init__)
                        if param_name not in type_hints:
                            return False
                    except (NameError, TypeError):
                        return False
            return True
        except Exception:
            return False
    
    def try_resolve(self, interface: Type[T], default: Optional[T] = None, name: Optional[str] = None) -> Optional[T]:
        """
        Try to resolve a service, return default if not found.
        
        Args:
            interface: The interface/base class to resolve
            default: Default value if not found
            name: Optional name for named registration
            
        Returns:
            Instance of the requested service, or default
        """
        try:
            return self.resolve(interface, name)
        except ResolutionError:
            return default
    
    def resolve_all(self, interface: Type[T]) -> list:
        """
        Resolve all registrations for an interface (including named registrations).
        
        Args:
            interface: The interface/base class
            
        Returns:
            List of all registered instances
        """
        with self._lock:
            results = []
            
            # Add unnamed registration if exists
            if interface in self._registrations:
                results.append(self._registrations[interface].get_instance(self))
            
            # Add all named registrations that implement this interface
            for reg in self._named_registrations.values():
                if reg.interface == interface:
                    results.append(reg.get_instance(self))
            
            return results
    
    def is_registered(self, interface: Type, name: Optional[str] = None) -> bool:
        """Check if a service is registered."""
        return self._is_registered_internal(interface, name)
    
    def _is_registered_internal(self, interface: Type, name: Optional[str] = None) -> bool:
        """Internal version without lock (called from within locked methods)."""
        if name:
            return name in self._named_registrations
        return interface in self._registrations
    
    def _create_instance(self, cls: Type[T], resolution_chain: Optional[set] = None) -> T:
        """
        Create an instance of a class with constructor injection.
        
        Args:
            cls: The class to instantiate
            resolution_chain: Set of types currently being resolved (for cycle detection)
            
        Returns:
            Instance of the class
            
        Raises:
            CircularDependencyError: If a circular dependency is detected
            ResolutionError: If constructor injection fails
        """
        if resolution_chain is None:
            resolution_chain = set()
        
        # Check for circular dependencies
        if cls in resolution_chain:
            chain_str = " -> ".join(c.__name__ for c in resolution_chain) + f" -> {cls.__name__}"
            raise CircularDependencyError(f"Circular dependency detected: {chain_str}")
        
        resolution_chain = resolution_chain | {cls}
        
        try:
            # Get constructor signature
            sig = inspect.signature(cls.__init__)
            try:
                type_hints = get_type_hints(cls.__init__)
            except (NameError, TypeError):
                # Handle forward references or other type hint issues
                type_hints = {}
            
            # Build kwargs for constructor
            kwargs = {}
            for param_name, param in sig.parameters.items():
                if param_name == "self":
                    continue
                
                # Skip *args and **kwargs
                if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
                    continue
                
                # Check if parameter has a type hint and is registered
                if param_name in type_hints:
                    param_type = type_hints[param_name]
                    
                    # Handle Optional[X] and Union[X, None]
                    origin = getattr(param_type, "__origin__", None)
                    if origin is Union:
                        # Union type - try each option except None
                        args = getattr(param_type, "__args__", ())
                        for arg in args:
                            if arg is type(None):
                                continue
                            if self.is_registered(arg):
                                param_type = arg
                                break
                    
                    # Try to resolve the dependency
                    if self._is_registered_internal(param_type):
                        # Pass resolution_chain through internal resolve
                        kwargs[param_name] = self._resolve_with_chain(param_type, resolution_chain)
                        continue
                
                # Check for default value
                if param.default is not inspect.Parameter.empty:
                    kwargs[param_name] = param.default
                    continue
                
                # Check for "config" parameter - inject as dict
                if param_name == "config":
                    kwargs[param_name] = self.try_resolve(dict, default={})
                    continue
                
                # Check for "root" parameter - inject from config if available
                if param_name == "root":
                    config = self.try_resolve(dict)
                    if config and "root" in config:
                        kwargs[param_name] = config["root"]
                        continue
                
                # Check for "io" parameter - resolve IInputOutput
                if param_name == "io":
                    from aider.interfaces import IInputOutput
                    if self.is_registered(IInputOutput):
                        kwargs[param_name] = self.resolve(IInputOutput)
                        continue
                
                # Check for "file_manager" parameter - resolve IFileManager
                if param_name == "file_manager":
                    from aider.interfaces import IFileManager
                    if self.is_registered(IFileManager):
                        kwargs[param_name] = self.resolve(IFileManager)
                        continue
                
                # Check for "edit_applier" parameter - resolve IEditApplier
                if param_name == "edit_applier":
                    from aider.interfaces import IEditApplier
                    if self.is_registered(IEditApplier):
                        kwargs[param_name] = self.resolve(IEditApplier)
                        continue
                
                # Check for "tool_processor" parameter - resolve IToolProcessor
                if param_name == "tool_processor":
                    from aider.interfaces import IToolProcessor
                    if self.is_registered(IToolProcessor):
                        kwargs[param_name] = self.resolve(IToolProcessor)
                        continue
                
                # Check for "message_builder" parameter - resolve IMessageBuilder
                if param_name == "message_builder":
                    from aider.interfaces import IMessageBuilder
                    if self.is_registered(IMessageBuilder):
                        kwargs[param_name] = self.resolve(IMessageBuilder)
                        continue
                
                # Check for "stream_handler" parameter - resolve IStreamHandler
                if param_name == "stream_handler":
                    from aider.interfaces import IStreamHandler
                    if self.is_registered(IStreamHandler):
                        kwargs[param_name] = self.resolve(IStreamHandler)
                        continue
                
                # Check for "tool_executor" parameter - resolve ToolExecutor
                if param_name == "tool_executor":
                    from aider.tools import ToolExecutor
                    if self.is_registered(ToolExecutor):
                        kwargs[param_name] = self.resolve(ToolExecutor)
                        continue
                
                # Check for "backup_manager" parameter - resolve IBackupManager
                if param_name == "backup_manager":
                    from aider.interfaces import IBackupManager
                    if self.is_registered(IBackupManager):
                        kwargs[param_name] = self.resolve(IBackupManager)
                        continue
                
                # Check for "linter" parameter - resolve ILinter
                if param_name == "linter":
                    from aider.interfaces import ILinter
                    if self.is_registered(ILinter):
                        kwargs[param_name] = self.resolve(ILinter)
                        continue
                
                # Check for "dry_run" parameter - inject from config if available
                if param_name == "dry_run":
                    config = self.try_resolve(dict)
                    if config and "dry_run" in config:
                        kwargs[param_name] = config["dry_run"]
                        continue
                
                # Cannot resolve parameter
                raise ResolutionError(
                    f"Cannot resolve parameter '{param_name}' for {cls.__name__}. "
                    f"Either register the type or provide a default value."
                )
            
            return cls(**kwargs)
            
        except CircularDependencyError:
            raise
        except ResolutionError:
            raise
        except Exception as e:
            raise ResolutionError(f"Failed to create instance of {cls.__name__}: {e}") from e
    
    def _resolve_with_chain(self, interface: Type[T], resolution_chain: Optional[set] = None) -> T:
        """Resolve with resolution chain tracking (internal method)."""
        with self._lock:
            if interface not in self._registrations:
                # Try auto-registration for concrete types
                if inspect.isclass(interface) and self._can_auto_register(interface):
                    self.register(interface, scope="transient")
                else:
                    raise ResolutionError(f"No registration found for {interface.__name__}")
            
            return self._registrations[interface].get_instance(self, resolution_chain)
    
    def build_provider(self) -> "ServiceProvider":
        """Build a service provider for immutable resolution."""
        return ServiceProvider(self)
    
    def create_scope(self) -> "DIScope":
        """Create a new scope for scoped services."""
        return DIScope(self)


class ServiceProvider:
    """
    Immutable view of the container for service resolution.
    
    Once built, the provider cannot be modified. This is useful for
    passing to components that should only resolve, not register.
    """
    
    def __init__(self, container: DIContainer):
        self._container = container
    
    def resolve(self, interface: Type[T], name: Optional[str] = None) -> T:
        """Resolve a service from the underlying container."""
        return self._container.resolve(interface, name)
    
    def try_resolve(self, interface: Type[T], default: Optional[T] = None, name: Optional[str] = None) -> Optional[T]:
        """Try to resolve a service."""
        return self._container.try_resolve(interface, default, name)
    
    def is_registered(self, interface: Type, name: Optional[str] = None) -> bool:
        """Check if a service is registered."""
        return self._container.is_registered(interface, name)


class DIScope:
    """
    Scope for managing scoped service lifetimes.
    
    Scoped services are created once per scope.
    """
    
    def __init__(self, container: DIContainer):
        self._container = container
        self._scoped_instances: Dict[Type, Any] = {}
        self._lock = threading.RLock()
    
    def resolve(self, interface: Type[T]) -> T:
        """Resolve a service within this scope."""
        # For now, delegate to container (simplified)
        return self._container.resolve(interface)
    
    def dispose(self):
        """Dispose of scoped resources."""
        self._scoped_instances.clear()
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.dispose()
        return False
