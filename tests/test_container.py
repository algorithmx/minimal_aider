"""
Tests for the Dependency Injection Container.
"""

import pytest
from aider.container import DIContainer, DIError, ResolutionError, CircularDependencyError


class TestDIContainer:
    """Test the DIContainer basic functionality."""

    def test_register_and_resolve_simple(self):
        """Test basic registration and resolution."""
        container = DIContainer()
        
        class IService:
            pass
        
        class Service(IService):
            def __init__(self):
                self.value = "service"
        
        container.register(IService, Service)
        result = container.resolve(IService)
        
        assert isinstance(result, Service)
        assert result.value == "service"

    def test_register_instance(self):
        """Test registering a pre-created instance."""
        container = DIContainer()
        
        class Service:
            def __init__(self):
                self.value = "singleton"
        
        instance = Service()
        container.register_instance(Service, instance)
        
        result1 = container.resolve(Service)
        result2 = container.resolve(Service)
        
        assert result1 is instance
        assert result2 is instance
        assert result1 is result2

    def test_singleton_scope(self):
        """Test singleton lifecycle."""
        container = DIContainer()
        
        class Counter:
            def __init__(self):
                self.count = 0
        
        container.register(Counter, Counter, scope="singleton")
        
        c1 = container.resolve(Counter)
        c1.count = 5
        c2 = container.resolve(Counter)
        
        assert c1 is c2
        assert c2.count == 5

    def test_transient_scope(self):
        """Test transient lifecycle."""
        container = DIContainer()
        
        class Item:
            def __init__(self):
                self.id = id(self)
        
        container.register(Item, Item, scope="transient")
        
        i1 = container.resolve(Item)
        i2 = container.resolve(Item)
        
        assert i1 is not i2
        assert i1.id != i2.id

    def test_constructor_injection(self):
        """Test automatic constructor injection."""
        container = DIContainer()
        
        class IDatabase:
            pass
        
        class Database(IDatabase):
            def query(self):
                return "data"
        
        class Service:
            def __init__(self, db: IDatabase):
                self.db = db
        
        container.register(IDatabase, Database)
        container.register(Service, Service)
        
        service = container.resolve(Service)
        
        assert isinstance(service.db, Database)
        assert service.db.query() == "data"

    def test_factory_registration(self):
        """Test factory function registration."""
        container = DIContainer()
        
        class Config:
            def __init__(self, value):
                self.value = value
        
        container.register_factory(Config, lambda: Config("from_factory"))
        
        config = container.resolve(Config)
        assert config.value == "from_factory"

    def test_resolve_unregistered_raises(self):
        """Test that resolving unregistered type with dependencies raises."""
        container = DIContainer()
        
        # Class with required parameter should not auto-register
        class UnknownWithDep:
            def __init__(self, required_dep: str):
                pass
        
        with pytest.raises(ResolutionError):
            container.resolve(UnknownWithDep)

    def test_try_resolve_returns_default(self):
        """Test try_resolve returns default for unregistered type with dependencies."""
        container = DIContainer()
        
        # Class with required parameter should not auto-register
        class UnknownWithDep:
            def __init__(self, required_dep: str):
                pass
        
        result = container.try_resolve(UnknownWithDep, default="fallback")
        assert result == "fallback"

    def test_named_registration(self):
        """Test named registrations."""
        container = DIContainer()
        
        class ILogger:
            pass
        
        class ConsoleLogger(ILogger):
            pass
        
        class FileLogger(ILogger):
            pass
        
        container.register(ILogger, ConsoleLogger, name="console")
        container.register(ILogger, FileLogger, name="file")
        
        console = container.resolve(ILogger, name="console")
        file = container.resolve(ILogger, name="file")
        
        assert isinstance(console, ConsoleLogger)
        assert isinstance(file, FileLogger)

    def test_is_registered(self):
        """Test registration checking."""
        container = DIContainer()
        
        class Service:
            pass
        
        assert not container.is_registered(Service)
        container.register(Service, Service)
        assert container.is_registered(Service)

    def test_optional_parameter(self):
        """Test that optional parameters use defaults."""
        container = DIContainer()
        
        class Service:
            def __init__(self, name: str = "default"):
                self.name = name
        
        container.register(Service, Service)
        
        service = container.resolve(Service)
        assert service.name == "default"

    def test_method_chaining(self):
        """Test fluent API with method chaining."""
        container = DIContainer()
        
        class A:
            pass
        
        class B:
            pass
        
        result = container.register(A, A).register(B, B)
        
        assert result is container
        assert container.is_registered(A)
        assert container.is_registered(B)

    def test_auto_registration_simple_class(self):
        """Test that classes with simple constructors are auto-registered on resolve."""
        container = DIContainer()
        
        # Class with only default parameters should auto-register
        class SimpleService:
            def __init__(self, value: str = "default"):
                self.value = value
        
        # Don't register explicitly
        service = container.resolve(SimpleService)
        
        assert isinstance(service, SimpleService)
        assert service.value == "default"


class TestAiderDIIntegration:
    """Test DI container integration with aider components."""

    def test_create_container(self):
        """Test creating the aider DI container."""
        from aider.di import create_container
        
        container = create_container({"root": "/tmp", "dry_run": True})
        
        assert container is not None
        assert container.is_registered("config")

    def test_container_provides_backup_manager_as_singleton(self):
        """Test that container provides BackupManager as singleton."""
        from aider.di import create_container
        from aider.backup import BackupManager
        from aider.interfaces import IBackupManager
        
        container = create_container()
        
        bm1 = container.resolve(IBackupManager)
        bm2 = container.resolve(IBackupManager)
        
        assert isinstance(bm1, BackupManager)
        # Both should be same instance since it's singleton
        assert bm1 is bm2

    def test_container_provides_linter(self):
        """Test that container can resolve Linter."""
        from aider.di import create_container
        from aider.linter import Linter
        from aider.interfaces import ILinter
        from aider.io import InputOutput
        
        container = create_container()
        
        # Register IO first
        container.register_instance(InputOutput, InputOutput())
        
        linter = container.resolve(ILinter)
        assert isinstance(linter, Linter)

    def test_container_uses_registered_instances(self):
        """Test that container uses pre-registered instances."""
        from aider.di import create_container
        from aider.backup import BackupManager
        from aider.io import InputOutput
        
        container = create_container()
        
        # Register custom instances
        custom_bm = BackupManager()
        io = InputOutput()
        container.register_instance(BackupManager, custom_bm)
        container.register_instance(InputOutput, io)
        
        # Resolve should return the same backup manager
        bm = container.resolve(BackupManager)
        assert bm is custom_bm
        
        # IO should also be the registered instance
        io_resolved = container.resolve(InputOutput)
        assert io_resolved is io

    def test_container_config_accessible(self):
        """Test that config is accessible from container."""
        from aider.di import create_container
        
        config = {"root": "/test", "verbose": True}
        container = create_container(config)
        
        retrieved_config = container.resolve("config")
        assert retrieved_config["root"] == "/test"
        assert retrieved_config["verbose"] is True
