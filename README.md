# HawkBridges

Programma Python per analizzare il minigioco di The Seven Deadly Sins: Origin e controllare Spazio usando la lunghezza visibile dell’asta. Il profilo incluso è ricavato da una partita reale su Windows. Qui il gioco gira con privilegi elevati e richiede un controller con privilegi compatibili per ricevere Spazio. I risultati sono nel [report sperimentale](REPORT.md).

[Anteprima del pannello](anteprima-overlay.png)

## Installazione

Apri un terminale nella cartella che contiene `requirements.txt`. Usa Python 3.10–3.13.

**Windows, PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**macOS e Linux**

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
```

Negli esempi sotto, `python` indica l’interprete dell’ambiente virtuale. Puoi usare direttamente il percorso indicato sopra.

| Sistema | Cattura | Finestra e tastiera |
| --- | --- | --- |
| Windows | DXGI con un monitor singolo, MSS come alternativa e su più monitor | Area client Win32 e SendInput |
| macOS | MSS / Quartz | Finestra in primo piano via AppKit, tasti Quartz. Servono i permessi di registrazione schermo e, per l’automazione, Accessibilità. |
| Linux | MSS su X11 | Finestra attiva tramite EWMH e tasti XTEST. Usa una sessione nativa X11 e un window manager EWMH. |

La cattura della finestra è stata verificata su Windows 11 a 3840 × 2160. macOS e Linux sono implementati e richiedono una prova con il gioco. Usa la modalità finestra senza bordi se la modalità esclusiva restituisce fotogrammi neri. Con `--capture mss` puoi scegliere il backend di cattura anche su Windows. [Documentazione MSS](https://python-mss.readthedocs.io/latest/usage.html) · [Documentazione DXcam](https://ra1nty.github.io/DXcam/) · [Specifiche XTEST](https://xorg.freedesktop.org/archive/X11R6.7.0/PDF/xtest.pdf)

### Privilegi di input su Windows

Esegui `python -m origin_stick --check-input` e porta il gioco in primo piano entro 15 secondi. Il comando legge i livelli di integrità dei processi e non invia tasti. Un controller con integrità standard (`0x2000`) non può inviare Spazio a un gioco con integrità elevata (`0x3000`). Il programma segnala questa condizione prima della prima pressione. [Microsoft, documentazione di SendInput e UIPI](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput)

Se il gioco parte con privilegi standard, usa un terminale standard. Se il gioco richiede privilegi elevati, apri PowerShell come amministratore, conferma UAC e avvia dall’interno della cartella del progetto con l’interprete dell’ambiente virtuale. L’esempio si arma appena vede una partita giocabile.

```powershell
.\.venv\Scripts\python.exe -m origin_stick --auto --start --one-run --log partita.jsonl
```

## Avvio

### Pannello sopra il gioco su Windows

Con i privilegi richiesti dal gioco, avvia `python -m origin_stick --overlay`. Se il gioco gira come amministratore, puoi anche aprire **Avvia overlay (amministratore).cmd** dopo aver installato l’ambiente `.venv` nella cartella del progetto. Conferma l’avvio nel popup di Windows.

Apri il minigioco e riporta la sua finestra in primo piano. Il pannello **Origin Stick** compare in alto a sinistra. Premi **Avvia** se la partita è già giocabile. A fine partita premi **Riprova e avvia** nel pannello. Il programma individua il pulsante del gioco, fa un solo clic e attende una scena giocabile prima di premere Spazio. **Ferma** mette in pausa l’automazione, **×** chiude il pannello. A fine partita il pannello resta disponibile per scegliere quando ripartire.

Il pannello conserva il focus del gioco e scompare quando passi a un’altra finestra. Se la modalità fullscreen esclusiva lo nasconde, usa la modalità finestra senza bordi del gioco.

### Terminale e analisi visiva

```text
python -m origin_stick --debug
python -m origin_stick --auto --log partita.jsonl
python -m origin_stick --auto --start --one-run --log prova.jsonl
```

Il primo comando è di sola analisi visiva. Per il secondo, apri il minigioco e usa **F8** per avviare o mettere in pausa. Il terzo attende una scena giocabile e si arma automaticamente. Apri o riavvia la partita nel gioco. Dopo l’avvio, lascia la finestra in primo piano durante gli attraversamenti. **F9** controlla l’anteprima e **F10** chiude il programma. I tasti si impostano con `--toggle`, `--debug-key` e `--quit`. Su portatili può servire **Fn**.

La finestra del gioco deve essere interamente sul desktop. Se l’anteprima prende il focus, riporta il gioco in primo piano e premi **F8** per riprendere. Tieni l’anteprima su un secondo monitor o accanto alla finestra di gioco. Il titolo predefinito riconosce anche «SevenDeadlySins». Se il tuo launcher espone un titolo diverso, passalo come espressione regolare a `--title`.

Solo la finestra selezionata e attiva può avviare una pressione. In caso di stop, errore o perdita di focus, il programma tenta subito di rilasciare l’eventuale pressione che ha avviato e interrompe il controllo. Un arresto forzato del processo può impedire la pulizia. Per analizzare un fallimento, apri il log JSONL e cerca gli eventi `press`, `growth`, `release`, `result` e `stop`. «Crescita dell’asta non visibile» indica che la risposta visiva attesa manca o che il rilevamento l’ha persa.

Il pannello crea un log per ogni avvio nella cartella `logs`. `stop` indica una pausa durante la partita, `exit` registra la chiusura del programma e `error` un errore segnalato. Se il bersaglio sparisce per qualche fotogramma, il pannello resta in ricerca e riprende appena lo riconosce. Un’interruzione della cattura durante la crescita rilascia Spazio.

## Calibrazione e misure

```text
python -m origin_stick.record acquisizione --seconds 45
python -m origin_stick.calibrate acquisizione --report analisi.json --profile profilo-locale.json
python -m origin_stick --auto --profile profilo-locale.json --log sessione.jsonl --save-profile profilo-aggiornato.json
```

Il registratore cattura la regione client solo mentre il gioco è in primo piano. In quei 45 secondi prova alcune pressioni di durata diversa e, se possibile, attraversa piattaforme con dislivelli differenti. La cartella di acquisizione deve essere nuova. Il calibratore estrae velocità, campioni delle rotazioni, stime di errore e spostamento della scena. Richiede almeno tre crescite e due arrivi misurabili prima di generare un profilo. Il file incluso `profilo.json` inizializza una sessione con il modello selezionato e la velocità mediana della prova Windows.

Il programma misura i tempi con un orologio monotono. Durante la crescita aggiorna la velocità con le osservazioni recenti, tiene conto dell’accelerazione e stima il primo ritardo dai fotogrammi iniziali. Quando la rotazione rende leggibile la lunghezza effettiva, aggiorna la stima del ritardo per gli attraversamenti successivi. `--save-profile` esporta gli aggiornamenti. Le durate di cattura, l’età del campione al rilascio e la stima del ritardo effettivo compaiono come metriche distinte. I valori senza campioni validi sono `null`.

Con DXGI su Windows la crescita viene seguita su una striscia stretta a risoluzione nativa. Quando riconosce una cadenza stabile, il controller sincronizza la pressione e il rilascio con gli aggiornamenti del gioco. Su piattaforme molto strette la lunghezza di un singolo scatto può superare la zona «Perfect». Le prove alle impostazioni attuali sono nel [report](REPORT.md).

La cattura riconosce le bande nere simmetriche e usa l’area di gioco per la mira e per il clic su «Riprova». La verifica offline copre finestre fino a 5120 × 1440 e cadenze simulate da 24 a 144 FPS. Dalla cartella del progetto, esegui `python -m unittest discover -s tests -v` per ripetere la suite inclusa, senza aprire il minigioco.

`capture.py` e `platform_io.py` gestiscono i backend. `vision.py` identifica piattaforme, personaggio, bersaglio e asta. `calibration.py` gestisce modello e stime. `control.py` contiene il controllo e la macchina a stati. Il programma usa i fotogrammi e le API standard per la tastiera.
