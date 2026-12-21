import menu

for ru in (True, False):
    for source in ('{}', '{\n  // Custom entry\n  "tools": {"label":"Tools"},\n}'):
        installed = menu.render(source, ru)
        assert menu.render(installed, ru) == installed
        assert menu.render(installed, ru, remove=True) == source
        rows = menu.parse(installed)
        assert set(rows) - set(menu.parse(source)) == set(menu.rows(ru))
        assert rows["omachrono.add"]["label"] == ("Добавить резервный диск" if ru else "Add Backup Disk")
        assert "omachrono.init" not in rows and "omachrono.connect" not in rows
        assert "learn" not in rows and "system" not in rows
        assert "hasHistory" in rows["omachrono.list"]["when"]
        assert "omachrono.restore" not in rows and "omachrono.schedule" not in rows
        for action in ("backup", "settings"):
            assert rows["omachrono." + action]["when"] == menu.PROFILE

for conflict in ('{"omachrono":{}}', '{"items":{}}', '{' + menu.BEGIN + '}'):
    try:
        menu.render(conflict, False)
    except ValueError:
        continue
    raise AssertionError(conflict)
