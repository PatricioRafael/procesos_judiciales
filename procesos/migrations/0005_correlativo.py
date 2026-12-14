from django.db import migrations, models


def verificar(apps, schema_editor):
    proceso = apps.get_model("procesos", "Proceso")
    grupos = proceso.objects.using(schema_editor.connection.alias).values(
        "categoria_id", "nro_correlativo"
    ).annotate(n=models.Count("pk"))
    if grupos.filter(n__gt=1).exists():
        raise RuntimeError("Existen correlativos duplicados por categoría. Conciliar antes de migrar.")


class Migration(migrations.Migration):
    dependencies = [("procesos", "0004_documentoproceso_estado_documentoproceso_extension_and_more")]
    operations = [
        migrations.RunPython(verificar, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="proceso",
            constraint=models.UniqueConstraint(
                fields=["categoria", "nro_correlativo"], name="proceso_correlativo_categoria"
            ),
        ),
    ]
