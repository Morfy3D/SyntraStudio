from syntra_studio import updater


def test_parse_version():
    assert updater.parse_version("v1.2.3") == (1, 2, 3)
    assert updater.parse_version("1.2.0") == (1, 2)
    assert updater.parse_version("0.1.0-dev5") == (0, 1)
    assert updater.parse_version("lixo") == (0,)


def test_is_newer():
    assert updater.is_newer("v0.2.0", "0.1.0")
    assert updater.is_newer("1.10.0", "1.9.9")
    assert not updater.is_newer("v0.1.0", "0.1.0")
    assert not updater.is_newer("1.0", "1.0.0")
    assert not updater.is_newer("0.0.9", "0.1.0")


def test_parse_release_picks_installer_asset():
    data = {
        "tag_name": "v1.4.0",
        "body": "novidades",
        "html_url": "https://example/rel",
        "assets": [
            {"name": "source.zip", "browser_download_url": "u0", "size": 1},
            {"name": "SyntraStudio-Setup-1.4.0.exe", "browser_download_url": "u1", "size": 1234},
        ],
    }
    r = updater.parse_release(data)
    assert (r.version, r.asset_name, r.asset_url, r.asset_size) == ("1.4.0", "SyntraStudio-Setup-1.4.0.exe", "u1", 1234)


def test_release_without_installer():
    r = updater.parse_release({"tag_name": "v2.0.0", "assets": []})
    assert r.asset_url is None
