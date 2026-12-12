from app import saludar


def test_saludar() -> None:
    assert saludar("mundo") == "Hola, mundo"
