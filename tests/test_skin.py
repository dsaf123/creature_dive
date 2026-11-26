"""The generated skin: reproducible, complete, and in step with the config."""

from skin import make_assets, png


def test_png_round_trip():
    img = [[(x * 40, y * 40, 7, 255 if (x + y) % 2 else 0) for x in range(5)] for y in range(3)]
    assert png.decode(png.encode(img)) == img


def test_assets_on_disk_match_the_generator(capsys):
    # If this fails after a species change, run: python -m skin.make_assets
    assert make_assets.main(["--check"]) == 0, capsys.readouterr().out


def test_every_species_has_a_sprite_and_a_shiny(config):
    images = make_assets.build(config)
    for sp in config.species:
        front, shiny = images[f"species/{sp.id}.png"], images[f"species/{sp.id}_shiny.png"]
        for img in (front, shiny):
            assert len(img) == len(img[0]) == make_assets.SPRITE
            assert any(p[3] for row in img for p in row)
        assert front != shiny
        # Only the outline may touch the frame's edge: no body pixel is cut off.
        edge = front[0] + front[-1] + [row[0] for row in front] + [row[-1] for row in front]
        assert all(p[3] == 0 or max(p[:3]) < 90 for p in edge), sp.id  # outlines are near-black


def test_sprites_are_deterministic(config):
    sp = config.species[0]
    assert make_assets.sprite(sp, False) == make_assets.sprite(sp, False)


def test_species_look_different(config):
    images = make_assets.build(config)
    fronts = [str(images[f"species/{sp.id}.png"]) for sp in config.species]
    assert len(set(fronts)) == len(fronts)


def test_every_species_has_a_body_plan(config):
    """skin/bodies.json covers the roster with known plans (a missing entry falls back to the type's plan)."""
    from skin import bodies

    data = bodies.load()
    for sp in config.species:
        assert sp.id in data, f"species {sp.id} has no body plan in skin/bodies.json"
        assert data[sp.id]["plan"] in bodies.PLANS


def test_unknown_species_falls_back_to_a_plan(config):
    from dataclasses import replace

    modded = replace(config.species[0], id=999)
    img = make_assets.sprite(modded, False)
    assert any(p[3] for row in img for p in row)
