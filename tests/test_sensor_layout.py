from syntra_studio.sensor_layout import (
    add_to_group,
    components_for,
    entries,
    merge_entries,
    move_entry,
    normalize_layout,
    set_card_collapsed,
    set_card_span,
    set_component_color,
    set_group_name,
    split_group,
)


def test_normalize_layout_keeps_order_and_adds_new_hardware():
    layout = normalize_layout(
        {
            "order": ["cpu", "gpu"],
            "components": {"cpu": {"color": "#123456"}},
            "groups": {},
        },
        ["gpu", "cpu", "ram"],
    )
    assert layout["order"] == ["cpu", "gpu", "ram"]
    assert layout["components"]["cpu"]["color"] == "#123456"
    assert components_for(layout, "ram") == ["ram"]


def test_merge_and_split_component_cards():
    layout = normalize_layout({}, ["cpu", "gpu", "ram"])
    gid = merge_entries(layout, "gpu", "cpu", group_id="@group:test")
    assert gid == "@group:test"
    assert entries(layout, ["cpu", "gpu", "ram"]) == [gid, "ram"]
    assert components_for(layout, gid) == ["cpu", "gpu"]
    assert split_group(layout, gid) == ["cpu", "gpu"]
    assert entries(layout, ["cpu", "gpu", "ram"]) == ["cpu", "gpu", "ram"]


def test_merge_existing_groups_and_add_third_component():
    layout = normalize_layout({}, ["cpu", "gpu", "ram"])
    gid = merge_entries(layout, "cpu", "gpu", group_id="@group:first")
    add_to_group(layout, "ram", gid)
    assert components_for(layout, gid) == ["gpu", "cpu", "ram"]
    assert entries(layout, ["cpu", "gpu", "ram"]) == [gid]


def test_card_preferences_are_independent_and_persistent():
    layout = normalize_layout({}, ["cpu", "gpu"])
    set_component_color(layout, "cpu", "#ff00aa")
    set_component_color(layout, "gpu", "#00ffaa")
    set_card_span(layout, "cpu", 3)
    set_card_collapsed(layout, "gpu", True)
    set_group_name(layout, "@group:missing", "ignored")
    assert layout["components"]["cpu"] == {"color": "#ff00aa", "span": 3}
    assert layout["components"]["gpu"] == {"color": "#00ffaa", "collapsed": True}


def test_move_entry_changes_order_only():
    layout = normalize_layout({}, ["cpu", "gpu", "ram"])
    move_entry(layout, "ram", -2)
    assert layout["order"] == ["ram", "cpu", "gpu"]
