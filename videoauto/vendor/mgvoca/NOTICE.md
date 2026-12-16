# Notice

## mg-voca (Malagasy text-to-speech)

Based on tiny-voca by n4ze3m (Apache-2.0, https://github.com/n4ze3m/tiny-voca). Changes: letter-level Malagasy front
end with stress, aligner based on the Malagasy speech-recognition model, Malagasy training, two Malagasy voices,
ONNX export. Licensed under Apache-2.0 (see LICENSE).

## Voices and training audio

The two voices are trained on recordings by two volunteer speakers (IDs IXtzHfrU, female; bReJIOgP, male) from the
**Afrivoice Malagasy dataset by Digital Umuganda**, licensed CC BY 4.0
(https://creativecommons.org/licenses/by/4.0/). We thank these volunteers and Digital Umuganda.
Modifications: resampling, loudness normalisation, quality filtering (bandwidth, noise, clipping), letter-level
alignment, machine-labelled transcripts for untranscribed clips. The volunteers did not sign a voice-product release;
the models are released under the dataset's CC-BY terms.

Text for the speech-recognition model that labelled some clips comes from the Meta Omnilingual ASR Corpus (CC BY 4.0)
and Afrivoice; the speech-recognition model is based on Omnilingual ASR by Meta (Apache-2.0).

## Text for the app's "About / Licenses" screen

Malagasy voices trained on the Afrivoice Malagasy dataset by Digital Umuganda (CC BY 4.0), with modifications
(resampling, filtering, alignment, machine-labelled transcripts). Text-to-speech based on tiny-voca (Apache-2.0).
