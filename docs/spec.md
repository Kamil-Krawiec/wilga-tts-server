# wilga-tts-server: specyfikacja

Status: **zatwierdzona 2026-12-17**. Zwięzły rejestr decyzji: [architecture.md](architecture.md).

## 1. Wizja produktu

Lekki, samodzielnie hostowany serwer TTS z polskimi i angielskimi głosami Wilgi. Działa na CPU, offline po pierwszym pobraniu modelu, uruchamiany jednym `docker run`. Mówi dwoma protokołami nad wspólnym silnikiem:

- **OpenAI Speech API** (`/v1/audio/speech`): działa od razu z Open WebUI, n8n, OpenAI SDK i skryptami.
- **MCP** (Streamable HTTP pod `/mcp`): dla agentów AI (Claude Desktop/Code, Cursor).

Tagline: *Polski głos offline dla Twoich aplikacji (OpenAI API) i agentów AI (MCP)*.

Wyróżniki:
1. Lepszy polski głos przy tej samej lekkości co Piper (hipoteza do weryfikacji w odcinku: porównanie Piper vs Wilga przez to samo API).
2. Nikt nie oferuje jeszcze Wilgi przez OpenAI API ani MCP. Projekty społeczności (wilga-wyoming, ha-polski-glos, wilga-umbrelos) celują w Home Assistant / Wyoming. Stan wyszukiwania z 2026-12-17: przeszukane tylko repozytoria GitHub.
3. Jeden kontener, offline, amd64 i arm64.
4. Ten sam silnik dla aplikacji i agentów.

Projekt jest niezależny i nieoficjalny. Nie używamy określenia „oficjalny serwer Wilgi”.

## 2. Użytkownicy i przypadki użycia

- **Self-hosterzy z Open WebUI:** polski głos w trybie rozmowy głosowej. Open WebUI dzieli odpowiedź na zdania i woła TTS dla każdego zdania.
- **Deweloperzy i automatyzacje (n8n, skrypty, OpenAI SDK):** zamiennik `tts-1` bez chmury.
- **Agenci przez MCP:** generowanie lektora do pliku (skrypt odcinka, wersja audio artykułu), lista głosów.
- **Powiadomienia głosowe z Claude Code:** hook z `curl` do API i lokalnym odtwarzaczem. To przykład w README, nie funkcja MCP.

Poza grupą docelową MVP: użytkownicy Home Assistant (Wyoming), których odsyłamy do wilga-wyoming.

## 3. Zakres MVP

- `POST /v1/audio/speech` (+ alias `/audio/speech`), streaming audio zdanie po zdaniu.
- `GET /v1/audio/voices`, `GET /v1/models` (+ alias `/v1/audio/models`), publiczny `GET /healthz`.
- MCP: narzędzia `speak` i `list_voices`, Streamable HTTP pod `/mcp`, w tym samym procesie.
- Formaty: `wav` i `pcm` natywnie, `mp3` i `opus` przez ffmpeg (pipe, także przy streamingu).
- Języki PL i EN, wszystkie głosy Wilgi.
- Wagi pobierane przy pierwszym starcie do wolumenu `/data`, potem praca offline.
- Bezpieczeństwo, limity i współbieżność (rozdz. 5).
- Docker multi-arch, wydania na tagach.
- Pliki GitHub Community Standards, NOTICE z licencjami.

## 4. Poza zakresem (z uzasadnieniem)

| Funkcja | Dlaczego nie teraz |
|---|---|
| Realtime API, WebSocket, STT, barge-in | Robimy tylko TTS; tryb głosowy Open WebUI działa na zwykłym endpoincie |
| Wyoming / Home Assistant | Istnieją wilga-wyoming i ha-polski-glos |
| Wiele backendów TTS | YAGNI |
| Generowanie dialogów, osobne narzędzie do długich tekstów | `speak` dzieli tekst na zdania; dłuższe teksty to kilka wywołań |
| `aac`, `flac` | Brak realnych klientów; zwracamy 400 |
| Mapowanie konkretnych głosów OpenAI na głosy Wilgi | Wystarcza jeden `DEFAULT_VOICE` |
| Link HTTP do pliku MCP (`/files/<id>`) | Dodatkowa powierzchnia ataku i sprzątanie |
| Obraz `:offline` z wbudowanymi wagami | Na żądanie użytkowników |
| Rate limiting per klient | Kolejka chroni CPU |
| Strona dokumentacji (MkDocs) | README wystarcza |
| Osobne klucze dla API i MCP | Niepotrzebna granulacja |
| **Plan 1.1:** pakiet PyPI (`uvx wilga-tts-server`) + MCP przez stdio | Drugi kanał wydań; dodamy bez zmian architektury |

## 5. Architektura techniczna

Stack: Python 3.12 (ta sama wersja w Dockerfile i CI), `uv` + `pyproject.toml`, aktualne FastAPI i uvicorn, oficjalne SDK `mcp`, `wilga` (zakres `>=0.3,<0.4`, do potwierdzenia przy starcie), ffmpeg w obrazie.

Moduły:
- `config.py`: zmienne środowiskowe i walidacja.
- `synthesis.py`: jedyne miejsce dotykające Wilgi. Ładowanie i rozgrzanie modeli, podział na zdania, semafor, kolejka, enkodowanie wav/pcm, ffmpeg na pipe.
- `api.py`: FastAPI, middleware auth, endpointy OpenAI.
- `mcp_server.py`: `speak`, `list_voices`, montowane pod `/mcp`, wywołuje `synthesis.py`.
- `__main__.py`: start HTTP oraz `--sd-activate` (systemd socket activation).

Modele i pamięć: ładowane są języki z `LANGUAGES` (domyślnie `pl,en`). Każdy model to jedna instancja w RAM na cały czas życia procesu, bez dynamicznego wyładowywania. `/healthz` zgłasza gotowość dopiero po załadowaniu. W README opisany tryb offline/air-gap: pobierasz raz, kopiujesz wolumen, ustawiasz `HF_HUB_OFFLINE=1`.

Współbieżność:
- Synteza w puli wątków.
- Semafor `MAX_CONCURRENT_SYNTHESIS` (domyślnie 1) obejmuje **pojedyncze zdanie**, więc żądania przeplatają się zdaniami.
- `MAX_QUEUE` (domyślnie 8). Ponad limit serwer zwraca 503 z `Retry-After`.
- `MAX_INPUT_CHARS=4096` dla API i MCP. Dłuższy tekst dostaje 400.
- `WILGA_THREADS` domyślnie równe liczbie rdzeni.
- Domyślne wartości korygujemy po benchmarku.

Ponowne użycie kodu z piper-tts-http-server (kopiujemy, nie robimy wspólnej biblioteki):
- middleware auth z testami;
- model żądania OpenAI z aliasami;
- konwersja ffmpeg, przerobiona na pipe;
- `--sd-activate` z plikami systemd/Quadlet (z podziękowaniem dla autora jednostek);
- workflow CI/CD.

Nie kopiujemy pobierania głosów Pipera ani uruchamiania go w subprocess.

Lekcje z Pipera, naprawione w nowym projekcie:
- kontener działał jako root, teraz uid 1000;
- zależności były przypięte do starych wersji, teraz są aktualne;
- Python 3.11 w Dockerfile i 3.12 w CI, teraz 3.12 wszędzie;
- `latest` publikowany przy każdym pushu, teraz tylko przy wydaniach;
- brak obrazu ARM64, teraz jest.

Zmienne środowiskowe: `API_KEY`, `PORT`, `DATA_DIR`, `LANGUAGES`, `DEFAULT_VOICE`, `WILGA_THREADS`, `MAX_CONCURRENT_SYNTHESIS`, `MAX_QUEUE`, `MAX_INPUT_CHARS`, `OUTPUT_DIR`, `OUTPUT_RETENTION_HOURS`, `MCP_AUDIO_MODE`, `ALLOWED_ORIGINS`.

## 6. Kontrakty

### OpenAI API

`POST /v1/audio/speech`:

| Pole | Zachowanie |
|---|---|
| `model` | Wymagane dla zgodności, ignorowane. Gdy brak `voice`, wartość `model` służy jako głos (zgodność z Open WebUI) |
| `input` | Tekst, maks. `MAX_INPUT_CHARS`; pusty tekst dostaje 400 |
| `voice` | Głos Wilgi (`dorota`, `marta`, `zosia`, `nela`, `tomasz`, `kuba`, `jerzy`, `emma`, `james`, `henry`). Nazwy OpenAI (`alloy` itd.) trafiają na `DEFAULT_VOICE`; nieznana inna nazwa dostaje 404 |
| `response_format` / `format` | `wav` (domyślnie), `pcm`, `mp3`, `opus`; `aac`/`flac` dostają 400 |
| `speed` | Przekazywane do Wilgi, zakres do ustalenia z biblioteką |
| `pitch_shift`, `pitch_range`, `sentence_gap` | Rozszerzenia opcjonalne |

Odpowiedź: audio streamowane w kawałkach, zdanie po zdaniu (chunked). Język wynika z głosu.

Kody odpowiedzi:
- 401: brak lub zły klucz;
- 503: brak skonfigurowanego klucza albo pełna kolejka (wtedy z `Retry-After`);
- 400: błędne dane;
- 404: nieznany głos.

`GET /v1/audio/voices` zwraca listę głosów z językiem. `GET /v1/models` zwraca listę zgodną z formatem OpenAI.

### MCP

- `speak(text, voice?, speed?, format?, filename?)`: maks. `MAX_INPUT_CHARS`.
  - `MCP_AUDIO_MODE=file` (domyślnie): zapis do `OUTPUT_DIR`. Nazwa pliku jest sanityzowana, nie wychodzi poza katalog i nigdy nie nadpisuje istniejącego pliku. Narzędzie zwraca tekst: ścieżkę względną, długość nagrania w sekundach, głos i format.
  - `inline`: zwraca `AudioContent` (base64), nic nie zapisuje.
  - `both`: zapis do pliku i `AudioContent`.
- `list_voices()`: głosy z językiem i domyślnym głosem.
- Retencja: domyślnie brak. `OUTPUT_RETENTION_HOURS>0` przy każdym zapisie usuwa starsze pliki zapisane przez nas (po prefiksie i rozszerzeniu). Nigdy nie usuwa podkatalogów ani obcych plików.

### Bezpieczeństwo

- `API_KEY` wymagany dla API, `/docs` i `/mcp` (Bearer, porównanie w stałym czasie). Brak klucza daje 503 (fail-closed), `/healthz` jest publiczne.
- Przykładowy compose publikuje port na `127.0.0.1`.
- `/mcp` odrzuca nieznany `Origin` (lista w `ALLOWED_ORIGINS`), żądania bez nagłówka `Origin` przechodzą.
- Kontener bez roota (uid 1000).
- Tekst żądania nie trafia do logów.

## 7. Kryteria akceptacji MVP

1. `docker run -e API_KEY=... -p 127.0.0.1:8000:8000 kamilkrawiec/wilga-tts-server` przy pierwszym starcie pobiera modele. `/healthz` zgłasza gotowość po ich załadowaniu. Po restarcie bez internetu serwer działa.
2. `curl` do `/v1/audio/speech` zwraca poprawny WAV 24 kHz po polsku i po angielsku, a także `mp3` i `opus`. `aac` dostaje 400.
3. Open WebUI z ustawionym adresem serwera czyta odpowiedzi głosem Wilgi, także w trybie rozmowy głosowej.
4. OpenAI SDK (Python) ze streamingiem otrzymuje pierwsze audio przed końcem syntezy długiego tekstu.
5. Claude Desktop/Code podłączony do `/mcp` z Bearerem wywołuje `list_voices` i `speak`, a plik pojawia się w wolumenie `OUTPUT_DIR`. Tryb `inline` zwraca audio.
6. Brak klucza, zły klucz, zdublowany nagłówek i nieznany `Origin` są odrzucane zgodnie z kontraktem.
7. Przy przepełnionej kolejce serwer zwraca 503 z `Retry-After`. Krótkie żądanie nie czeka na zakończenie długiego.
8. Obraz działa na amd64 i arm64, bez roota, a wydanie na tagu publikuje go do Docker Hub i GHCR.
9. Repo spełnia GitHub Community Standards. README zawiera quick start, sekcję „Podłącz do…”, licencje i bezpieczeństwo. `docs/benchmarks.md` zawiera wyniki z co najmniej dwóch różnych maszyn (ze sprzętem), oddzielone od wartości deklarowanych przez twórców.

## 8. Strategia testów i benchmarków

Testy w trzech warstwach:
1. **Unit ze stubem Wilgi:**
   - podział na zdania, semafor, kolejka i 503;
   - enkodowanie i ffmpeg na pipe;
   - sanityzacja nazw plików i retencja;
   - config.
2. **API i MCP ze stubem:**
   - kontrakt OpenAI (aliasy, głosy, formaty, kody błędów, streaming);
   - testy auth z Pipera rozszerzone o `/mcp` i `Origin`;
   - narzędzia MCP przez klienta z SDK.
3. **Integracja z prawdziwą Wilgą:** krótki tekst PL i EN, uruchamiana w CI przy push i PR, z cache Hugging Face. Do tego smoke test zbudowanego obrazu przed wydaniem.

Benchmark `scripts/bench.py`, uruchamiany ręcznie, nie w CI:
- mierzy RTF, czas do pierwszego audio, RAM procesu i przepustowość przy współbieżności 1, 2 i 4;
- stałe teksty: krótkie zdanie, akapit, 4096 znaków;
- sam wypisuje sprzęt (CPU, rdzenie, RAM, system, architektura), wersję Wilgi i datę;
- wyniki trafiają do `docs/benchmarks.md`, z sekcją „deklarowane przez twórców” oddzieloną od „zmierzone przez nas”.

Sprzęt do pomiarów: co najmniej dwie różne maszyny (np. desktop i VPS), każda z pełnym opisem sprzętu. Dodatkowo porównanie z Piperem tym samym skryptem jako materiał do odcinka.

Reguła w `AGENTS.md` repo (generyczna):
- każdy PR: wszystkie trzy warstwy testów przechodzą lokalnie, wynik w opisie PR;
- PR dotykający syntezy, współbieżności, enkodowania lub zależności: dodatkowo `scripts/bench.py --quick`, wynik razem ze sprzętem w opisie PR.

## 9. Repozytorium, licencje, instrukcje dla agentów

- Publiczne repo `Kamil-Krawiec/wilga-tts-server`, bez organizacji. Obraz `kamilkrawiec/wilga-tts-server` oraz `ghcr.io/kamil-krawiec/wilga-tts-server`. Serwer MCP nazywa się `wilga-tts`. Marka Kod Zero widoczna w README i opisie repo.
- Licencje:
  - `LICENSE` (MIT) obejmuje tylko nasz kod;
  - `NOTICE.md` opisuje Wilgę (CC BY-NC 4.0: model, dane i pakiet) oraz tiny-voca (Apache-2.0);
  - README wprost informuje, że obraz Docker i model są **tylko do użytku niekomercyjnego**;
  - etykieta OCI `org.opencontainers.image.licenses="MIT AND CC-BY-NC-4.0"`;
  - próbki audio traktujemy jako NC.
- Community Standards: README, LICENSE, CODE_OF_CONDUCT, CONTRIBUTING, SECURITY, szablony issue i PR, opis i tematy repo.
- Instrukcje dla agentów:
  - **w gicie, generyczne:** `AGENTS.md`, `CLAUDE.md` (z odwołaniem `@AGENTS.md`), skille, hooki;
  - **lokalnie, w `.gitignore`:** `CLAUDE.local.md`, `AGENTS.local.md`, `.claude/settings.local.json` z osobistą konfiguracją kontrybutora.

## 10. CI/CD

- **Push i PR:**
  - lint i testy (trzy warstwy);
  - build obrazu bez publikacji.
- **Tag `vX.Y.Z` lub GitHub Release:**
  - multi-arch build (`linux/amd64,linux/arm64`, Buildx + QEMU, cache rejestru);
  - smoke test obrazu;
  - push do Docker Hub i GHCR z tagami `X.Y.Z`, `X.Y`, `latest`.
- Sekrety Docker Hub te same co w Piperze. GHCR przez `GITHUB_TOKEN`.
- Jeśli build ARM64 przez QEMU okaże się za wolny, rozważymy natywny runner ARM.

## 11. Plan implementacji (każdy krok przez PR, Draft → Ready for review)

0. **Założenie repo:** publiczne `Kamil-Krawiec/wilga-tts-server`, pliki Community Standards, LICENSE/NOTICE, `AGENTS.md`/`CLAUDE.md`, `.gitignore` z plikami lokalnymi, ta specyfikacja jako `docs/spec.md` i `docs/architecture.md`, szkielet `pyproject.toml`, CI z lintem i testami.
1. **Rdzeń syntezy:** `config.py` i `synthesis.py` (ładowanie, zdania, semafor, kolejka, wav/pcm), testy unit oraz integracja z prawdziwą Wilgą. Na tym etapie potwierdzamy faktyczne API biblioteki (`speed`, wątki, cache).
2. **OpenAI API:** `api.py`, auth skopiowane z Pipera, streaming, ffmpeg na pipe (`mp3`/`opus`), testy kontraktu i auth.
3. **MCP:** `mcp_server.py`, tryby audio, `OUTPUT_DIR`, retencja, `Origin`, testy przez klienta SDK.
4. **Docker i CD:** Dockerfile bez roota, compose na 127.0.0.1, systemd/Quadlet, multi-arch release workflow, smoke test.
5. **Benchmark:** `scripts/bench.py`, pomiary na co najmniej dwóch maszynach, `docs/benchmarks.md`, korekta domyślnych wartości.
6. **Dokumentacja i demo:** README (EN z polskim wstępem, „Podłącz do…”, tabela głosów, konfiguracja), próbki `docs/samples/`, nagranie demo.
7. **Wydanie `v0.1.0`** i zebranie feedbacku przed odcinkiem.

## 12. Publikacja i promocja

1. Wydanie MVP, potem zbieranie feedbacku od wczesnych użytkowników i poprawki. Odcinek „Repo na warsztat” powstaje w trakcie prac.
2. Odcinek na YouTube. Tego samego dnia post na LinkedIn i X oraz w społecznościach: r/selfhosted, polskie społeczności AI i Home Assistant.
3. Zgłoszenia do list awesome-mcp-servers i awesome-selfhosted.
4. Po publikacji repo i działającym MVP: wiadomość do Lion AI i autorów projektów społeczności (wilga-wyoming, ha-polski-glos, wilga-umbrelos). Wysyłka tylko za zgodą maintainera.

## Otwarte fakty do potwierdzenia na starcie implementacji

- Aktualna wersja `wilga` na PyPI i jej dokładne zależności (strona PyPI zablokowała automatyczne pobranie).
- Zakres `speed` i sposób ustawiania liczby wątków w bibliotece.
- Katalog cache modeli (`HF_HOME` vs własny) i działanie z `HF_HUB_OFFLINE=1`.
- Czy montowanie Streamable HTTP z SDK `mcp` pod FastAPI wspiera walidację `Origin` natywnie.
