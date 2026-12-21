"""Libera a Pdt. Programar los 8 casos HW incluidos en la regularización de Operaciones.

La excepción de fechas ya los marcaba como regularizables, pero si seguían en
Pdt. de Presupuesto no se movían y la vista de Culminado no los mostraba.
"""
from services import regularizacion as reg


def instalar():
    if not reg.activo('Operaciones'):
        return 0
    return reg.liberar_casos_operaciones('Sistema', solo_excepcion=True)
