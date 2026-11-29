# HawkBridges

Programma Python per automatizzare il minigioco di The Seven Deadly Sins: Origin. Il controller osserva la crescita dell’asta e preme e rilascia Spazio in base alla lunghezza del bersaglio.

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

Usa la modalità finestra senza bordi se la modalità esclusiva restituisce fotogrammi neri. Con `--capture mss` puoi scegliere il backend di cattura anche su Windows. [Documentazione MSS](https://python-mss.readthedocs.io/latest/usage.html) · [Documentazione DXcam](https://ra1nty.github.io/DXcam/) · [Specifiche XTEST](https://xorg.freedesktop.org/archive/X11R6.7.0/PDF/xtest.pdf)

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

## Calibrazione

Il controller carica `profilo.json` all’avvio e adatta la stima di crescita e ritardo durante la partita. Usa `--profile` per caricare un profilo personalizzato e `--save-profile` per salvare gli aggiornamenti della sessione.

Con DXGI su Windows il controller segue la crescita dell’asta su una striscia a risoluzione nativa e sincronizza la pressione e il rilascio quando rileva una cadenza stabile. La cattura riconosce le bande nere simmetriche e usa l’area di gioco per la mira e per il clic su «Riprova».

`capture.py` e `platform_io.py` gestiscono i backend. `vision.py` identifica piattaforme, personaggio, bersaglio e asta. `calibration.py` gestisce modello e stime. `control.py` contiene il controllo e la macchina a stati. Il programma usa i fotogrammi e le API standard per la tastiera.
