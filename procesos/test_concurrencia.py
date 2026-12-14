from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.db import connection, connections, transaction
from django.test import TransactionTestCase

from catalogos.models import Categoria, Juzgado, EstadoProceso
from procesos.models import Proceso
from procesos.services.integridad import siguiente_correlativo


@skipUnless(connection.vendor == "postgresql", "Requiere bloqueos de PostgreSQL")
class CorrelativosConcurrentes(TransactionTestCase):
    def test_crear_simultaneamente(self):
        categoria = Categoria.objects.create(nombre="Civil")
        estado = EstadoProceso.objects.create(nombre="Inicial")
        juzgado = Juzgado.objects.create(nombre="Primero")
        barrera = Barrier(2)

        def insertar():
            try:
                barrera.wait(timeout=10)
                with transaction.atomic():
                    numero = siguiente_correlativo(categoria)
                    Proceso.objects.create(categoria=categoria, estado_actual=estado,
                                           juzgado=juzgado, nro_correlativo=numero)
                    return numero
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futuros = [pool.submit(insertar) for _ in range(2)]
            self.assertEqual({f.result(timeout=20) for f in futuros}, {"1", "2"})
