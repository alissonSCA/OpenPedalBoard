import numpy as np

from openpedalboard.app import main
from openpedalboard.core.chain import PedalChain
from openpedalboard.core.profiles import apply_profile
from openpedalboard.render import render, synth_guitar_riff


def test_synth_riff_is_normalized():
    audio = synth_guitar_riff(48000)
    assert audio.shape[0] == 1 and audio.shape[1] > 48000
    assert 0.4 < np.max(np.abs(audio)) <= 0.5 + 1e-6


def test_render_changes_signal():
    audio = synth_guitar_riff(48000)
    chain = PedalChain()
    apply_profile(chain, "Guitarra")
    out = render(chain, audio, 48000)
    assert out.shape[1] == audio.shape[1]
    assert np.max(np.abs(out)) <= 0.99 + 1e-6
    assert not np.allclose(out[0], audio[0], atol=1e-3)


def test_cli_render_writes_file(tmp_path):
    from pedalboard.io import AudioFile

    out = tmp_path / "saida.wav"
    assert main(["--render", str(out), "--profile", "Baixo"]) == 0
    with AudioFile(str(out)) as f:
        assert f.frames > 0 and f.samplerate == 48000
