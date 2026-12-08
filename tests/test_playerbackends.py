import builtins
import configparser
import sys
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from scyseqtools.encoder.playerbackends import (
    MpvPlayerBackend,
    PlayerBackendError,
    VlcPlayerBackend,
    configured_backend_name,
    normalize_backend_name,
)


def playercontrol_section(backend=None):
    config = configparser.ConfigParser()
    config.add_section("playercontrol")
    if backend is not None:
        config["playercontrol"]["backend"] = backend
    return config["playercontrol"]


def test_configured_backend_name_defaults_to_vlc():
    assert configured_backend_name(playercontrol_section()) == "vlc"


def test_configured_backend_name_accepts_explicit_vlc():
    assert configured_backend_name(playercontrol_section("vlc")) == "vlc"


def test_configured_backend_name_accepts_explicit_mpv():
    assert configured_backend_name(playercontrol_section("mpv")) == "mpv"


def test_configured_backend_name_normalizes_case_and_spacing():
    assert configured_backend_name(playercontrol_section(" MPV ")) == "mpv"


def test_configured_backend_name_rejects_invalid_backend():
    with pytest.raises(PlayerBackendError, match="Unsupported media player backend"):
        configured_backend_name(playercontrol_section("bad-player"))


def test_normalize_backend_name_defaults_to_vlc_for_empty_value():
    assert normalize_backend_name("") == "vlc"


def test_mpv_explains_how_to_install_the_python_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "mpv", None)
    with pytest.raises(PlayerBackendError, match=r"MPV.*pip install.*scyseqtools\[mpv\]"):
        MpvPlayerBackend("clip.wav")


@pytest.mark.parametrize("platform, binding, backend, instructions", [
    ("win32", "mpv", MpvPlayerBackend, r"MPV.*64-bit.*libmpv-2\.dll.*PATH"),
    ("linux", "mpv", MpvPlayerBackend, r"MPV.*sudo apt install libmpv1"),
    ("win32", "vlc", VlcPlayerBackend, r"VLC.*Install 64-bit VLC"),
    ("linux", "vlc", VlcPlayerBackend, r"VLC.*sudo apt install vlc"),
])
def test_native_library_error_has_platform_installation_instructions(monkeypatch, platform,
                                                                     binding, backend, instructions):
    real_import = builtins.__import__

    def missing_library(name, *args, **kwargs):
        if name == binding:
            raise OSError("Native library unavailable")
        return real_import(name, *args, **kwargs)

    with monkeypatch.context() as environment:
        environment.setattr(sys, "platform", platform)
        environment.setattr(builtins, "__import__", missing_library)
        with pytest.raises(PlayerBackendError, match=instructions):
            backend("clip.wav")


def test_mpv_restores_tks_x11_error_handler_after_termination(monkeypatch):
    lifecycle = Mock()
    native_player = SimpleNamespace(duration=1.0, play=Mock(), terminate=lifecycle.terminate)
    monkeypatch.setitem(sys.modules, "mpv", SimpleNamespace(MPV=Mock(return_value=native_player)))
    monkeypatch.setattr("scyseqtools.encoder.playerbackends._preserve_x11_error_handler",
                        lambda: lifecycle.restore)
    with monkeypatch.context() as environment:
        environment.setattr(sys, "platform", "linux")
        backend = MpvPlayerBackend("clip.mp4", window_id=123)
        backend.close()
    assert lifecycle.mock_calls == [call.terminate(), call.restore()]


def test_vlc_waits_for_pause_before_exposing_seek(monkeypatch):
    states = SimpleNamespace(Playing=3, Paused=4, Ended=6, Error=7)
    monkeypatch.setitem(sys.modules, "vlc", SimpleNamespace(State=states))
    monkeypatch.setattr("scyseqtools.encoder.playerbackends.time.sleep", lambda delay: None)
    backend = object.__new__(VlcPlayerBackend)
    backend._player = Mock()
    backend._player.get_state.side_effect = [1, 2, states.Playing, states.Paused]
    backend.load("clip.wav")
    backend._player.set_pause.assert_called_once_with(do_pause=1)
    assert backend._player.get_state.call_count == 4
