# Laughs and sighs (Beta)

!!! note "Beta"

    This is a trial version. The clips, the pauses and the tags may still change. Tell us what you hear in a [GitHub issue](https://github.com/Kamil-Krawiec/wilga-tts-server/issues/new).

Put a tag in your text and the Polish voice `nela` laughs or sighs at that place. The sounds are short recordings, AI generated, that the server puts into the speech. They are for **non-commercial** use only.

| Tag | What you hear | Takes |
|---|---|---|
| `[śmiech]` | a laugh | 2 |
| `[chichot]` | a giggle | 4 |
| `[westchnienie]` (or `[westchnięcie]`) | a sigh | 3 |
| `[ulga]` | a sound of relief | 3 |

`[smiech]`, without Polish letters, works too. A tag may stand at the start, in the middle or at the end of a sentence.

## Listen

All samples were made by the server, at the default speed of `nela` (1.35). None is edited afterwards.

### A laugh

"Chciałam zrobić nam wspólne zdjęcie, [śmiech] a przez pięć minut nagrywałam własne czoło."

[sounds-laugh.mp3](samples/sounds-laugh.mp3)

### A giggle

"Wiem, kto podjada czekoladę z szuflady. [chichot] Masz ją jeszcze na brodzie."

[sounds-giggle.mp3](samples/sounds-giggle.mp3)

### A sigh

"[westchnienie] Autobus uciekł mi sprzed nosa, a następny jest za czterdzieści minut."

[sounds-sigh.mp3](samples/sounds-sigh.mp3)

### Relief

"[ulga] Znalazłam portfel. Cały dzień leżał w lodówce, obok masła."

[sounds-relief.mp3](samples/sounds-relief.mp3)

### All four in one scene

"Komputer zaczął aktualizację tuż przed oddaniem projektu. [westchnienie] Pół godziny czekania, ale plik ocalał. [ulga] Potem szef pyta, czemu przyszłam w kapciach. [chichot] Patrzę w dół, a tam lewy w biedronki, [śmiech] a prawy w kratkę."

[sounds-scene.mp3](samples/sounds-scene.mp3)

### A dialogue of two voices

Only `nela` has sounds; `kuba` just talks.

- `nela`: Kuba, podlałeś kwiatki, kiedy mnie nie było?
- `kuba`: Jasne. Codziennie rano, nawet w niedzielę.
- `nela`: [westchnienie] Ten w salonie jest sztuczny.
- `kuba`: To wyjaśnia, czemu w ogóle nie rośnie.
- `nela`: [śmiech] Dobrze, że chociaż kaktus to przeżył.
- `kuba`: Widzisz? Do kaktusów mam rękę.
- `nela`: Kaktusa podlewała sąsiadka.

[sounds-dialogue.mp3](samples/sounds-dialogue.mp3)

### With and without a tag

"Umyłam wszystkie okna w mieszkaniu i właśnie zaczął padać deszcz. [westchnienie]"

[sounds-pair-with.mp3](samples/sounds-pair-with.mp3)

The same sentence without the tag:

[sounds-pair-without.mp3](samples/sounds-pair-without.mp3)

### How these samples were made

The server was run from the source that added the tags, and asked for `mp3` (mono, 24 kHz, 64 kbit/s). Only the dialogue sends a `speed`: one `speed` of 1.35 for both voices, so that `kuba` talks at the same pace as `nela`.

`sound_seed` repeats the choice of takes. Where a sample has a laugh, we picked a seed that gives the take `smiech_03`, because the other one was sometimes weaker in the middle of a sentence. The other samples use seed 1.

| Sample | `sound_seed` |
|---|---|
| laugh | 0 |
| giggle | 1 |
| sigh | 1 |
| relief | 1 |
| scene | 4 |
| dialogue | 0 |
| with and without a tag | 1 |

## Try it yourself

The tags are not in a release yet. The steps below run the server from the source on GitHub. You need [uv](https://docs.astral.sh/uv/) and git. The first start downloads the package and the models.

### With your agent

Paste this into Claude Desktop, VS Code, Codex or another agent that can use MCP tools. It is the same on every system.

```text
Help me try the laughs and sighs of the Polish voice nela in
wilga-tts-server (a beta).

1. Read https://kamil-krawiec.github.io/wilga-tts-server/mcp/ to see how
   an MCP server is connected to the app we are in.
2. Check that uv and git are installed. If one is missing, tell me how to
   install it and wait.
3. Run this once, wait for "Application startup complete", then stop it:
   uvx --from git+https://github.com/Kamil-Krawiec/wilga-tts-server wilga-tts-server
   This downloads everything before the app needs it.
   If port 8000 is taken, set PORT to another one.
4. Add an MCP server named wilga-sounds, over stdio:
   command: uvx
   arguments:
   --from git+https://github.com/Kamil-Krawiec/wilga-tts-server wilga-tts-server --stdio
   environment: OUTPUT_DIR = an absolute path to a folder of mine
   Show me the change first and wait for my yes.
5. Tell me if I have to restart or reload the app.
6. Then call the speak tool of wilga-sounds with voice nela, no speed,
   and this text:
   [westchnienie] Znowu nie przeszły testy. [chichot] Dobra, naprawiam.
   Tell me where the file is, so I can play it.
   After that, let me give you my own sentences.

If you cannot run commands or edit files here, give me the exact text to
type or paste and say where.
The tags are [śmiech], [chichot], [westchnienie] and [ulga].
```

### In your browser

1. Run `uvx --from git+https://github.com/Kamil-Krawiec/wilga-tts-server wilga-tts-server`.
2. Open <http://127.0.0.1:8000/playground>. No key is needed there unless you set `API_KEY`.
3. Choose the voice `nela`, write a text with tags and press **Speak**. Leave the speed slider alone.

The tags also work in `POST /v1/audio/speech` and in the MCP tools `speak` and `speak_dialogue`. All the rules (pauses, seeds, subtitles) are in the [README](../README.md#sounds-polish-voice-nela).

## How the sounds were made

1. We made 104 first sounds with several models and kept 19.
2. We made 322 whole sentences with a sound in them.
3. A sound cut out and put into Nela's speech passed in only 3 of 12 sentences.
4. We fixed the pauses and the loudness. After that, 6 of 7 sounds that had been weak passed.
5. We made 196 more recordings, mostly laughs.
6. We ended with 12 clips: 2 laughs, 4 giggles, 3 sighs and 3 sounds of relief.
7. In sentences made by the server, 10 of 12 passed at speed 1.35 and 2 of 11 at speed 1.2. This is why `nela` now speaks at 1.35 by default.

We judged the sounds by listening, and not every round was run the same way:

- **Rules for passing:** for the first pilot (step 1) we did not write them down before listening. We did that only from step 2 on.
- **Blind listening:** the last round (step 7) was not blind to speed, because its page showed the speed of each sentence. The earlier rounds were blind.

### What these numbers are worth

- One person did the judging. You may hear it differently.
- The sets are small.
- Our rule asked for at least 3 laugh clips. The laugh is in with 2.
- Better pauses are the probable cause of the improvement in step 4, not a proven one.

These counts come from tests made before the samples above; the samples are new sentences and were not part of them.

### Why we did not train a model

A model learns from examples, and our examples would have been these same clips pasted into speech. We trained nothing.

## Limits and license

- Only the voice `nela` has sounds. Other voices leave the tags out.
- There are only 2 laughs, so you will soon hear the same one again.
- The sounds fit best at the default speed, 1.35.
- The sounds are AI generated and made to sound close to Nela, not identical. No recording of a real person was used.
- **Non-commercial use only.** The sounds follow a synthetic sample of Nela made with Wilga (CC BY-NC 4.0). The models used to make them and their licenses are listed in [NOTICE](../NOTICE.md#sounds-ai-generated-non-commercial).

## Tell us what you hear

[Open an issue](https://github.com/Kamil-Krawiec/wilga-tts-server/issues/new). The most useful ones have:

- the text with its tags, the `speed` and the `sound_seed` (without one, the takes are random),
- what sounded wrong: the sound itself, the pause, the loudness or the voice,
- what you listened on, such as headphones or a phone speaker.

Issues are public, so do not paste private text.
