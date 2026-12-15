"""Step 2 of 3: every project-level connection, login, discovery run and screen is COPIED to each feature of the project,
then the project-level rows are removed. (A project without features has nothing to attach them to; they are dropped.)"""
from django.db import migrations


def copy_to_features(apps, schema_editor):
    Feature = apps.get_model("db", "Feature")
    AppConnection = apps.get_model("db", "AppConnection")
    TestLogin = apps.get_model("db", "TestLogin")
    DiscoveryRun = apps.get_model("db", "DiscoveryRun")
    LocatorScreen = apps.get_model("db", "LocatorScreen")
    LocatorElement = apps.get_model("db", "LocatorElement")

    for feature in Feature.objects.all():
        pid = feature.project_id
        for c in AppConnection.objects.filter(project_id=pid, feature__isnull=True):
            AppConnection.objects.create(project_id=pid, feature=feature, base_url=c.base_url, environment=c.environment)
        for l in TestLogin.objects.filter(project_id=pid, feature__isnull=True):
            TestLogin.objects.create(project_id=pid, feature=feature, role=l.role, username=l.username, password_enc=l.password_enc, position=l.position)
        run_map = {}
        for r in DiscoveryRun.objects.filter(project_id=pid, feature__isnull=True):
            copy = DiscoveryRun.objects.create(
                project_id=pid, feature=feature, scope=r.scope, start_url=r.start_url, screen_name=r.screen_name, status=r.status,
                engine_status=r.engine_status, pages=r.pages, elements=r.elements, validated=r.validated, inferred=r.inferred,
                skipped_unresolved=r.skipped_unresolved, notes=r.notes, message=r.message, finished_at=r.finished_at)
            DiscoveryRun.objects.filter(id=copy.id).update(started_at=r.started_at)  # auto_now_add ignores a given value
            run_map[r.id] = copy.id
        for s in LocatorScreen.objects.filter(project_id=pid, feature__isnull=True).prefetch_related("elements"):
            ns = LocatorScreen.objects.create(project_id=pid, feature=feature, name=s.name, aliases=s.aliases, path=s.path, page_url=s.page_url,
                                              page_type=s.page_type, discovery_run_id=run_map.get(s.discovery_run_id), position=s.position)
            LocatorElement.objects.bulk_create([
                LocatorElement(screen=ns, name=e.name, aliases=e.aliases, type=e.type, strategy=e.strategy, value=e.value, role=e.role,
                               params=e.params, within=e.within, status=e.status, note=e.note, position=e.position)
                for e in s.elements.all()])

    # project-level rows are gone (screens first: elements cascade from them)
    LocatorScreen.objects.filter(feature__isnull=True).delete()
    DiscoveryRun.objects.filter(feature__isnull=True).delete()
    TestLogin.objects.filter(feature__isnull=True).delete()
    AppConnection.objects.filter(feature__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [("db", "0004_feature_scope_add")]
    operations = [migrations.RunPython(copy_to_features, migrations.RunPython.noop)]
