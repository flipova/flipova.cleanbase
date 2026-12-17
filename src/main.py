"""Point d'entrée de l'application (utilisé par `flet run` et `flet build`)."""
import flet as ft

from effaceur.ui.app import main

if __name__ == "__main__":
    ft.run(main)
