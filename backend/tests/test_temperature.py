from app.services.temperature import CELSIUS, FAHRENHEIT, resolve_temperature_placeholders


def test_resolve_defaults_to_celsius():
    assert resolve_temperature_placeholders("It reached {{temp:30.0}} today.") == "It reached 30°C today."


def test_resolve_converts_to_fahrenheit():
    assert resolve_temperature_placeholders("It reached {{temp:30.0}} today.", FAHRENHEIT) == "It reached 86°F today."


def test_resolve_drops_trailing_zero():
    assert resolve_temperature_placeholders("Averaged {{temp:22.0}}.", CELSIUS) == "Averaged 22°C."


def test_resolve_keeps_one_decimal_when_not_round():
    assert resolve_temperature_placeholders("Averaged {{temp:22.5}}.", CELSIUS) == "Averaged 22.5°C."


def test_resolve_handles_negative_values():
    assert resolve_temperature_placeholders("Dropped to {{temp:-5.0}}.", FAHRENHEIT) == "Dropped to 23°F."


def test_resolve_handles_multiple_placeholders():
    text = "Ranged from {{temp:18.0}} to {{temp:26.0}}."
    assert resolve_temperature_placeholders(text, CELSIUS) == "Ranged from 18°C to 26°C."


def test_resolve_leaves_text_without_placeholders_untouched():
    assert resolve_temperature_placeholders("Everything stayed in range.") == "Everything stayed in range."
