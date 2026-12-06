# Data Studio

Flaxon can mount [tortoise-orm-studio](https://github.com/aldanedev-create/tortoise-orm-studio), a browser data
viewer and editor for your Tortoise models, next to Admin.

```bash
pip install "flaxon[studio]"
```

The `fullstack` starter enables it in debug mode at `/studio`. To add it to any project:

```python
from flaxon.db.admin import configure_admin
from flaxon.integrations.studio import mount_studio

dashboard = configure_admin(app)
mount_studio(app, prefix="/studio", read_only=True, dashboard=dashboard)
```

## Behaviour

- **Same login as Admin.** Studio accepts the Admin session cookie, limited to users holding `admin.superuser`
  (change with `permission=`). The signed-in user is recorded as the actor in Studio's audit log.
- **Read-only by default.** Pass `read_only=False` (starter: `FLAXON_STUDIO_READ_ONLY=false`) to allow edits.
- **Your database.** Studio runs inside the application's own Tortoise context, so it sees the same models
  and connection as the rest of the app. Flaxon's internal `flaxon_admin` models are hidden (`hide_internal=False`
  to show them).
- **Fails closed.** Outside debug mode `mount_studio` raises unless Admin or an `auth=` hook is provided.
  In debug with neither, Studio's own localhost-only default applies.

## Notes

- `mount_asgi` does not run Flaxon middleware for the mounted app, so trusted-host checks and Flaxon's security
  headers do not apply under `/studio`. Studio sends its own CSP and `nosniff` headers.
- Set `FLAXON_STUDIO=false` to switch it off. It defaults to `FLAXON_DEBUG`.
