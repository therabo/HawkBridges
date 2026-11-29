# Report sperimentale · Origin Stick

**29 novembre 2026 · Windows 11 · 3840 × 2160**

La partita automatica con il controller calibrato è arrivata al termine del timer. Le singole pressioni, le stime di ritardo e i risultati sono in [verifica-automatica.json](verifica-automatica.json). Le misurazioni della partita manuale sono in [misurazioni.json](misurazioni.json).

## Partita automatica dopo la correzione

| Misura | Risultato |
| --- | ---: |
| Risultato finale del gioco | Tempo scaduto |
| Punteggio | 15.000, nuovo record |
| Piattaforme attraversate | 41 |
| Perfect / Great / Good | 26 / 14 / 1 |
| Percentuale di Perfect | 63,4% |
| Attraversamenti falliti o interrotti | 0 |
| Errore assoluto stimato medio / massimo | 4,17 / 12,95 px a 720 px di altezza |
| Deviazione standard dell’errore con segno | 5,21 px a 720 px di altezza |
| Dal rilascio all’arrivo confermato, in media | 1,55 s |
| Durata media della chiamata di cattura durante la crescita | 6,69 ms |
| Età media dell’ultimo campione di crescita al rilascio | 50,54 ms |
| Ritardo effettivo del rilascio stimato, in media | 71,90 ms |

Il riepilogo del gioco conferma punteggio e giudizi. Il controller ha ricostruito l’errore orizzontale da 41 traiettorie. Il ritardo effettivo è inferito dalla lunghezza raggiunta e comprende la risposta del gioco e la latenza visiva.

## Blocco di input e correzione

Il controller iniziale aveva un token di integrità standard (`0x2000`) e la finestra del gioco apparteneva a un processo elevato (`0x3000`), nella stessa sessione e sullo stesso desktop. In una prova con il gioco in primo piano, il tasto non risultava premuto in nessuno dei 20 campioni acquisiti durante i 534 ms successivi al comando e l’asta non è comparsa. Avviato allo stesso livello tramite UAC, il controller ha fatto crescere l’asta. La verifica preventiva ora segnala il blocco prima di inviare Spazio. [Microsoft, limiti di SendInput e UIPI](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput)

Nella prima prova con i privilegi allineati il bersaglio era a 173,5 px e l’asta ha raggiunto circa 214,5 px. Il ritardo effettivo stimato era 96,3 ms. La correzione inizializza il ritardo dai primi fotogrammi di crescita, aggiorna la stima misurando l’asta in rotazione e include l’accelerazione nel calcolo del rilascio. Il profilo distribuito lascia il ritardo da stimare durante la partita.

## Partita con input manuale

Il riepilogo del gioco ha riportato **12 piattaforme attraversate, 1 Perfect (8,3%), 4 Great e 7 Good**. Il tentativo successivo è fallito perché l’asta era troppo lunga. Sono state ricostruite 13 traiettorie dai fotogrammi, inclusa quella fallita.

| Misura | Risultato |
| --- | ---: |
| Fotogrammi della finestra | 396 |
| Cadenza mediana della registrazione MSS | 12,37 fotogrammi/s |
| Durata media della chiamata di cattura MSS nella registrazione | 56,77 ms |
| Velocità mediana di crescita a 720 px di altezza | 444,2 px/s |
| Velocità mediana nella parte iniziale / finale dei tratti visibili | 389,7 / 502,9 px/s |
| Durata dei tratti di crescita visibile | 0,31–0,68 s |
| RMSE medio degli adattamenti lineari / quadratici | 5,14 / 1,87 px |
| Dislivello osservato tra le due piattaforme | −24 a +52 px |
| Rotazione osservata, dal primo fotogramma inclinato all’angolo finale | 0,27 s in media |
| Dal primo fotogramma inclinato allo spostamento rilevabile della scena | 0,97 s in media, 12 arrivi |
| Errore orizzontale assoluto medio / massimo stimato | 21,34 / 44,24 px |
| Deviazione standard dell’errore orizzontale con segno | 23,55 px |

Le distanze e gli errori sono normalizzati a 720 px di altezza. L’errore orizzontale è ricostruito dal raggio visibile durante la rotazione e dall’angolo all’arrivo. Il valore include incertezza di campionamento e segmentazione. Il conteggio dei Perfect proviene dal gioco. Con un solo Perfect la soglia esatta del giudizio resta indeterminata.

La crescita accelera durante i tratti osservati. Il modello in uso prende il perno sul bordo destro della piattaforma corrente e il bersaglio al centro della striscia gialla sul piano di appoggio. L’angolo previsto dalla congiungente ha avuto un RMSE di **0,51°** sugli arrivi misurabili, contro **7,19°** per l’ipotesi di un ponte orizzontale. La stima dell’angolo finale usa la vicinanza all’angolo atteso come filtro, quindi il confronto non è una validazione indipendente.

I campioni dello stato di Spazio erano tutti inattivi. La lunghezza iniziale al comando, le durate effettive di pressione e le latenze dal comando alla crescita o all’arresto restano senza misura. La durata della rotazione è misurata a partire dal primo fotogramma inclinato, con una cadenza mediana intorno a 81 ms.

## Tentativi precedenti con privilegi standard

| Prova | Esito |
| --- | --- |
| Prima pressione, dopo l’avvio manuale di una partita | Bersaglio 224 px. La chiamata Win32 è ritornata dopo circa 0,09 ms. Nessuna crescita rilevata. Il controller ha rilasciato Spazio e si è fermato dopo 0,37 s. |
| Seconda pressione, a partita già attiva | Stesso bersaglio. La chiamata Win32 è ritornata dopo circa 0,10 ms. Nessuna crescita rilevata. Il controller ha rilasciato Spazio e si è fermato dopo 0,39 s. |

Le due prove sopra sono state effettuate prima di confrontare i privilegi. La chiamata `SendInput` ha accettato l’evento nel flusso di input, mentre il gioco elevato non ha ricevuto la pressione. Dopo l’allineamento dei livelli, la risposta di crescita è stata osservata nella prima prova.

## Pannello in sovraimpressione

- Su Windows a 3840 × 2160, il pannello è rimasto visibile sopra il gioco. Il clic sul pannello ha avviato il controllo con il gioco in primo piano. In questa prova sono stati completati 13 attraversamenti, 9 Perfect. Quando il focus è passato a un’altra finestra, il controller ha interrotto il tentativo in corso.
- Partendo da «GAME OVER» e senza premere «Riprova» manualmente, il riavvio ha inviato un solo clic sul pulsante del gioco. Dopo circa 1,35 s ha iniziato a far crescere l’asta. Il primo attraversamento è stato giudicato Perfect.
- Il bersaglio «Riprova» è stato verificato su due schermate reali a tre scale. Una prova locale ha verificato anche la conversione delle coordinate con origine negativa del desktop e l’attesa della nuova scena dopo il clic.
- La partita riavviata dal pannello è arrivata a 30 attraversamenti e 16 Perfect. L’automazione si è fermata davanti a una distanza di 489,5 px, oltre il vecchio limite fisso di 420 px. Il limite ora dipende dallo spazio effettivamente visibile sopra il perno. Il bersaglio è stato accettato riproducendo il fotogramma reale, e il rilevatore ha misurato un’asta di prova di 509 px.

## Verifiche locali

- Su sei fotogrammi reali a tre scale, il centro e la quota della piattaforma successiva sono rimasti entro 3 px dai riferimenti visivi e le aste presenti entro 5 px. Sono stati verificati anche i segnali di avvio, Good, Great, Perfect, errore e fine partita.
- Con un orologio e input simulati localmente, il controller ha percorso gli stati di crescita, rilascio e attraversamento, pianificato il rilascio entro 1 px dal bersaglio del test e rilasciato Spazio alla perdita del focus.
- In due serie di 24 letture per backend della finestra reale a 4K, le mediane di cattura sono state **5,61–6,79 ms via DXGI** e **50,39–65,17 ms via MSS**. Il rilevamento sui fotogrammi multiscala ha impiegato 5,8–6,0 ms in mediana. Queste misure escludono la risposta del gioco e il ritardo del display.

La cattura e le prove nel gioco sono state eseguite solo su Windows. I backend per macOS e Linux/X11 fanno parte del sorgente e restano da provare nelle rispettive sessioni grafiche.

## Ottimizzazione di precisione e diagnosi dello stop

Il log della partita riavviata dal pannello mostra uno stop a 78,05 secondi con «Nessun bersaglio stabile e verificabile». Il fotogramma mostra una piattaforma a 489,5 px dal perno e il codice della prova aveva un limite di 420 px. Il limite è stato sostituito dalla lunghezza visibile sopra il perno. In seguito sono state attraversate piattaforme a oltre 500 px. Il pannello ora registra il motivo della pausa o chiusura in `logs` e continua a cercare un bersaglio quando il riconoscimento è temporaneamente incerto.

Per la crescita, la riduzione della regione di cattura e il timestamp DXGI riducono l’età del campione al rilascio. Una prova ha inoltre sincronizzato entrambi i comandi con la cadenza dell’asta. Nei campioni utili vicino al rilascio, la mediana è **16,66 ms per scatto e 8,33 px a 720 px di altezza**. Il display operava a 3840 × 2160 a 60 Hz. [Microsoft, timestamp di Desktop Duplication](https://learn.microsoft.com/windows/win32/api/dxgi1_2/ns-dxgi1_2-dxgi_outdupl_frame_info)

La fase della pressione deve essere coerente con quella del rilascio. Arrotondare solo il rilascio allo scatto del fotogramma ha dato 9 Perfect su 20. La sincronizzazione di entrambi ha dato 48 su 58, con 22 su 22 quando la banda gialla misurava oltre 8 px. Sulle bande da 8 px o meno ha dato 26 su 36. Per esempio, con una banda di 6 px e un bersaglio a circa 229,2 px, il modello ha misurato un’asta di 225,5 px e stima circa 233,8 px allo scatto seguente. Entrambi i valori sono oltre 3 px dal bersaglio. Queste stime descrivono i limiti osservati a 60 FPS e non sostituiscono il giudizio del gioco.

| Prova | Perfect / attraversamenti | Percentuale | Età media del campione al rilascio |
| --- | ---: | ---: | ---: |
| Pannello prima della correzione di precisione | 16 / 30 | 53,3% | 51,97 ms |
| Curva di pressione e cattura locale | 41 / 55 | 74,5% | 18,34 ms |
| Sincronizzazione della pressione e del rilascio | 48 / 58 | 82,8% | 13,95 ms |
| Sincronizzazione e scelta della lunghezza raggiungibile | **51 / 57** | **89,5%** | **12,23 ms** |

L’ultima prova ha avuto zero attraversamenti falliti, **29 Perfect su 29** con banda oltre 8 px e **22 su 28** sulle bande più strette. Ha percorso otto distanze superiori a 420 px, fino a 517 px. Il contatore include gli attraversamenti completati prima del limite di 145 secondi impostato per la prova. Il limite non è attivo nell’avvio normale dal pannello. Il 99% complessivo resta da verificare. I dati per attraversamento sono in [verifica-automatica.json](verifica-automatica.json).

## Verifica offline di risoluzioni e cadenze

Il riconoscimento è stato verificato su fotogrammi già salvati, ridimensionati e adattati per rappresentare finestre da **640 × 360 a 5120 × 1440**. La verifica copre 14 risoluzioni e 16 configurazioni, comprese 4:3, 16:10, ultrawide e finestre con bande nere. Tutte le configurazioni hanno individuato i sei bersagli di riferimento, le aste presenti, i sei segnali visivi della partita e la posizione di «Riprova». Gli scarti massimi rispetto ai riferimenti del test sono 3 px per la posizione del bersaglio e 4 px per la lunghezza dell’asta, riportati a 720 px di altezza. Il rilevamento dell’area di gioco è stato controllato anche sui 396 fotogrammi archiviati in quattro configurazioni.

Il controller ha completato **312 attraversamenti simulati** in 78 combinazioni. Il simulatore separa la cadenza del gioco da quella dell’acquisizione e include cadenze irregolari, fotogrammi saltati e tre scale di analisi. Le cadenze fisse testate sono **24, 30, 45, 60, 75, 90, 120 e 144 FPS**. L’errore assoluto tra la lunghezza dell’asta simulata e il bersaglio del controller è stato in media 3,19 px, con un massimo di 12,83 px a 720 px. In 16 prove congiunte, il rilevamento dei pixel e il rilascio simulato hanno funzionato insieme a quattro risoluzioni e quattro cadenze. Lo scarto massimo in queste prove è stato 5,62 px.

La suite controlla anche che il sincronizzatore usi la cadenza misurata, che la barra venga rilasciata se la misura diventa obsoleta e che il clic su «Riprova» rispetti l’area del gioco e l’origine della finestra. Questi risultati riguardano fotogrammi archiviati e input simulati. Restano da misurare sul sistema reale il comportamento dei driver di acquisizione e la percentuale di Perfect alle altre risoluzioni e frequenze.
