"""Project management commands using the same settings and mounted modules as the server."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import importlib
import os
import sys
from pathlib import Path
from typing import Any

from flaxon._imports import import_attribute, import_module
from flaxon.config import Settings, management_mode

TORTOISE_ORM: dict[str, Any] = {}


def load_application(application: str) -> Any:
    """Load the application."""
    module_name, attribute = application.split(":", 1)
    token = management_mode.set(True)
    try:
        app = getattr(importlib.import_module(module_name), attribute)
    finally:
        management_mode.reset(token)
    if not hasattr(app, "db") or not hasattr(app.db, "configuration"):
        raise ValueError("Use Flaxon.from_settings() in app.py for ORM management commands")
    return app


def admin_store(settings: Any) -> Any:
    """Perform the admin store operation for this subsystem."""
    if getattr(settings, "ADMIN_STORE_BACKEND", "sqlite") == "orm":
        ormadmin_store_type = import_attribute("flaxon.db.admin_store", "ORMAdminStore")

        return ormadmin_store_type(settings.DATABASE_URL)
    admin_store_type = import_attribute("flaxon.admin.services", "AdminStore")

    path = Path(settings.ADMIN_STORAGE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    return admin_store_type(str(path))


def setup_admin(settings: Any, username: Any = None) -> None:
    """Perform the setup admin operation for this subsystem."""
    admin_auth_type = import_attribute("flaxon.admin.services", "AdminAuth")

    store = admin_store(settings)
    username = (username or input("Administrator username: ")).strip()
    if not username:
        raise ValueError("A username is required")
    if store.get("users", username) is not None:
        raise ValueError("That administrator already exists")
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Confirm password: "):
        raise ValueError("Passwords do not match")
    if not password:
        raise ValueError("A password is required")
    auth = admin_auth_type(users=[], store=store, strict_permissions=True)
    if len(password) > auth.password_validator.max_length:
        maximum = auth.password_validator.max_length
        raise ValueError(f"Password must be no more than {maximum} characters long.")
    if not getattr(settings, "DEBUG", False) and auth.password_validator.validate(password):
        print(
            "Warning: this password does not meet the recommended strength policy. "
            "Use a long, unique password for production. Your chosen password will still be accepted.",
            file=sys.stderr,
        )
    # Interactive project setup permits the owner's choice. Other Admin account
    # creation and password changes retain their configured validation policy.
    record = auth.add_user({
        "username": username,
        "password_hash": auth.hasher.hash(password),
        "roles": ["administrator"],
        "permissions": ["admin.superuser"],
    })

    def create(existing: Any) -> None:
        if existing:
            raise ValueError("That administrator already exists")
        existing.update(record)

    store.mutate("users", username, create, default={})
    print(f"Administrator '{username}' created. Sign in at /admin/login.")


def _project_command_parser() -> Any:
    parser = argparse.ArgumentParser(description="Manage your Flaxon project")
    commands = parser.add_subparsers(dest="command", required=True)
    copy_store = commands.add_parser(
        "migrate-admin-store", help="Copy a legacy SQLite Admin store into an empty migrated ORM store"
    )
    copy_store.add_argument("source")
    commands.add_parser("build", help="Compile and optimize Teloce assets for production")
    commands.add_parser("check", help="Validate settings, model discovery, and Admin registration")
    typecheck = commands.add_parser(
        "typecheck", help="Type-check TypeScript in Teloce components and templates (needs pytscheck)"
    )
    typecheck.add_argument(
        "--no-templates", action="store_true", help='Check only <script lang="ts"> blocks and .ts files'
    )
    typecheck.add_argument("--json", action="store_true", help="Print findings as JSON")
    make = commands.add_parser("makemigrations", help="Generate Python migrations from models")
    make.add_argument("labels", nargs="*")
    make.add_argument("--name")
    make.add_argument("--empty", action="store_true")
    migration = commands.add_parser("migrate", help="Apply migrations, or show their status / plan")
    migration.add_argument("targets", nargs="*")
    migration.add_argument("--status", action="store_true")
    migration.add_argument("--plan", action="store_true")
    sql = commands.add_parser("sqlmigrate", help="Preview migration SQL")
    sql.add_argument("label")
    sql.add_argument("migration")
    sql.add_argument("--backward", action="store_true")
    commands.add_parser("shell", help="Open an ORM-aware interactive shell (install IPython)")
    admin = commands.add_parser("setup-admin", aliases=["createsuperuser"])
    admin.add_argument("--username")
    server = commands.add_parser("runserver", help="Run the development server")
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=8000)
    server.add_argument("--no-reload", action="store_true")
    return parser


def _orm_command_arguments(args: Any) -> Any:
    cli = ["-c", "flaxon.management.TORTOISE_ORM"]
    if args.command == "makemigrations":
        cli += ["makemigrations", *args.labels]
        if args.name:
            cli += ["--name", args.name]
        if args.empty:
            cli += ["--empty"]
    elif args.command == "migrate":
        cli += ["history" if args.status else "migrate", *args.targets]
        if args.plan and not args.status:
            cli += ["--dry-run"]
    elif args.command == "sqlmigrate":
        cli += ["sqlmigrate", args.label, args.migration]
        if args.backward:
            cli += ["--backward"]
    else:
        cli += ["shell"]
    return cli


def _prepare_project_root(project_root: Any) -> None:
    if project_root is not None:
        root = Path(project_root).resolve()
        os.chdir(root)
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))


def execute(
    argv: Any = None, *, settings: str = "settings", application: str = "app:app", project_root: Any = None
) -> Any:
    """Run project commands; the generated management.py only calls this function."""
    _prepare_project_root(project_root)
    parser = _project_command_parser()
    # Preserve existing module command parsing and argument handling.
    args_list = list(sys.argv[1:] if argv is None else argv)
    known = {
        "build",
        "check",
        "typecheck",
        "makemigrations",
        "migrate",
        "sqlmigrate",
        "shell",
        "setup-admin",
        "createsuperuser",
        "runserver",
        "migrate-admin-store",
        "-h",
        "--help",
    }
    if args_list and args_list[0] not in known:
        console_type = import_attribute("flaxon.cli.console", "Console")
        create_parser = import_attribute("flaxon.cli.main", "create_parser")

        custom_args = create_parser().parse_args(args_list)
        command = custom_args._commands[custom_args.command]
        return command.run(custom_args, console_type())
    args = parser.parse_args(args_list)
    try:
        project_settings = Settings(settings)
        if args.command == "migrate-admin-store":
            if getattr(project_settings, "ADMIN_STORE_BACKEND", "sqlite") != "orm":
                raise ValueError("Set ADMIN_STORE_BACKEND = 'orm' first")
            store = admin_store(project_settings)
            try:
                print(store.import_sqlite(args.source))
            finally:
                store.close()
            return 0
        if args.command in {"setup-admin", "createsuperuser"}:
            setup_admin(project_settings, args.username)
            return 0
        if args.command == "runserver":
            uvicorn = import_module("uvicorn")

            uvicorn.run(application, host=args.host, port=args.port, reload=not args.no_reload)
            return 0
        app = load_application(application)
        return _run_application_command(app, args)
    except (ValueError, OSError, ImportError, RuntimeError) as error:
        parser.exit(1, f"Error: {error}\n")


def _typecheck(app: Any, args: Any) -> Any:
    """Type-check every registered Teloce UI source (application and module folders) with pytscheck."""
    integration = getattr(app, "teloce", None)
    if integration is None:
        raise ValueError(
            "No Teloce UI is configured. Call app.use_teloce() before the app.is_management guard; "
            "backend-only projects do not need typecheck."
        )
    try:
        command = import_attribute("teloce.cli.typecheck", "typecheck_command")
    except ImportError as error:
        raise ValueError(
            "This Teloce version has no typecheck command. Upgrade teloce-py and install the extra: "
            'pip install --upgrade "teloce-py[typecheck]"'
        ) from error
    paths = [str(source.directory) for source in integration.sources]
    if not paths:
        raise ValueError("No Teloce UI source directories are registered; configure app.use_teloce().")
    options = argparse.Namespace(
        paths=paths,
        no_templates=args.no_templates,
        no_strict=False,
        project_root=integration.project_root,
        json=args.json,
    )
    return command(options)


def _run_application_command(app: Any, args: Any) -> Any:
    """Dispatch asset and ORM commands without running application startup hooks."""
    if args.command == "build":
        integration = getattr(app, "teloce", None)
        if integration is None:
            raise ValueError(
                "No Teloce UI is configured. Call app.use_teloce() before "
                "the app.is_management guard; backend-only projects do not need build."
            )
        app.debug = False
        integration.options.update({
            "mode": "production",
            "production": True,
            "dev": False,
            "minifier": "minifyjs",
            "bundler": "minifyjs",
            "minify": True,
            "bundle": True,
            "source_maps": False,
            "hash_assets": True,
            "extract_css": True,
        })
        result = integration.build()
        if result.get("failed") or result.get("errors"):
            raise RuntimeError("Teloce production build failed; deployment must stop.")
        print(f"Built {result.get('compiled', 0)} Teloce components: {integration.build_dir}")
        return 0
    if args.command == "typecheck":
        return _typecheck(app, args)
    TORTOISE_ORM.clear()
    TORTOISE_ORM.update(app.db.configuration())
    if args.command == "check":
        tortoise_context_type = import_attribute("tortoise.context", "TortoiseContext")

        async def check() -> None:
            async with tortoise_context_type() as context:
                await context.init(config=TORTOISE_ORM, init_connections=False)

        asyncio.run(check())
        registry_type = import_attribute("flaxon.admin.registry", "Registry")
        register_project_models = import_attribute("flaxon.db.admin", "register_project_models")

        register_project_models(app, registry_type())
        print("Settings, models, and Admin registrations passed. No database schema was changed.")
        return 0
    app.settings.prepare_database_directory()
    run_cli_async = import_attribute("tortoise.cli.cli", "run_cli_async")

    cli = _orm_command_arguments(args)
    return asyncio.run(run_cli_async(cli))
