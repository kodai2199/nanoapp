# Installare e aggiornare

!!! abstract "In breve"
    NanoApp si installa nell’account dell’utente: non servono diritti di amministratore né un Python già presente sul
    computer. Ci sono sette modi per installarlo, da scegliere in base a come si preferisce installare e aggiornare i programmi
    su quel computer:

    | Metodo | Sistemi | Aggiornamenti |
    |---|---|---|
    | [Riga di installazione](#one-line): un comando nel terminale | Windows, macOS, Linux | dall’app, con **Aggiorna**{.ui} |
    | [Installer](#installer): si scarica e si apre con un doppio clic | Windows, macOS, Linux | dall’app, con **Aggiorna**{.ui} |
    | [winget](#managers) | Windows | `winget upgrade kodai2199.NanoApp` |
    | [Homebrew](#managers) | macOS | `brew upgrade nanoapp` |
    | [AUR](#managers), `nanoapp-bin` | Arch Linux | con l’helper AUR |
    | [Zip portatile](#zip): si estrae e si avvia, senza installare nulla | Windows, macOS, Linux | scaricando lo zip della nuova versione |
    | [AppImage](#appimage): un solo file, senza installare nulla | Linux | scaricando il nuovo file AppImage |

## La riga di installazione {#one-line}

In Windows, da PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.ps1 | iex"
```

In macOS e Linux:

```sh
curl -LsSf https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.sh | sh
```

Il comando installa uv, se sul computer manca, e poi l’ultima release di NanoApp con un Python tutto suo; infine crea l’icona e
avvia l’app. Lo stesso comando, eseguito di nuovo, ripara un’installazione danneggiata o aggiorna una versione vecchia.

Per installare una versione diversa dall’ultima, la si indica prima di lanciare il comando: in Windows con
`$env:NANOAPP_VERSION = "0.7.0"`, seguito dalla riga, in macOS e Linux con `curl -LsSf <indirizzo> | NANOAPP_VERSION=0.7.0 sh`.

??? note "Dettagli: i passaggi stampati e le opzioni"
    Il comando stampa una riga per ogni passaggio. Se un passaggio non riesce si ferma lì e dice quale passaggio è fallito, per
    quale motivo e quale riga eseguire di nuovo.

    1. uv, versione 0.9 o successiva: si usa quello già presente nel percorso di sistema, altrimenti lo installa l’installer
       ufficiale di uv, che scrive solo nelle cartelle dell’utente.
    2. La versione: quella indicata da `NANOAPP_VERSION`, oppure l’ultima release; mai una versione ancora in sviluppo.
    3. L’elenco dei pacchetti compilati per la release e delle versioni con cui è stata collaudata.
    4. NanoApp, installato con un Python tutto suo.
    5. L’icona, descritta in [Le icone](#icons).
    6. L’avvio di NanoApp.

    Per installare su molti computer sono utili `NANOAPP_NO_SHORTCUTS=1`, che salta la creazione dell’icona, e
    `NANOAPP_NO_START=1`, che salta l’avvio. Con `UV` si indica quale uv usare.

## L’installer da aprire con un doppio clic {#installer}

Nella [pagina delle release](https://github.com/kodai2199/nanoapp/releases/latest) c’è un file per ciascun sistema, che fa le
stesse cose della riga di installazione per la release da cui proviene.

| Sistema | File |
|---|---|
| Windows | `NanoApp-Setup.exe` |
| macOS | `Install-NanoApp-macos.zip`: si estrae e poi si apre `Install NanoApp.command` |
| Linux | `install-nanoapp.sh`: si esegue dal gestore di file oppure con `sh install-nanoapp.sh` |

I file non sono firmati; che cosa comporta è spiegato in [L’avviso al primo avvio](#warnings).

## Lo zip portatile {#zip}

Nella pagina delle release c’è anche uno zip per ogni sistema: `NanoApp-<versione>-windows.zip`, `-macos.zip` e `-linux.zip`.
Lo si può estrarre dove si vuole, anche su una chiavetta USB o in una cartella in cui non è possibile installare nulla, e poi si
avvia:

- in Windows `NanoApp.exe`;
- in macOS `NanoApp.command`;
- in Linux `nanoapp`.

Lo zip contiene un Python tutto suo, NanoApp, uv e i plugin forniti con l’app, già preparati, per cui funziona anche senza rete.
Non crea icone (lo segnala **Crea le icone**{.ui} in [Diagnostica](settings.md#doctor)) e conserva le impostazioni nella
posizione consueta, non dentro lo zip. Per passare a una nuova versione si scarica il nuovo zip: la riga che annuncia
l’aggiornamento porta direttamente al download. Per aggiungere un plugin da Git, però, servono comunque Git e la rete.

## AppImage per Linux {#appimage}

`NanoApp-<versione>-x86_64.AppImage`, anch’esso nella pagina delle release, è lo zip per Linux racchiuso in un unico file. Per
usarlo lo si rende eseguibile, con `chmod +x NanoApp-*-x86_64.AppImage` oppure dal gestore di file con **Proprietà**,
**Consenti l’esecuzione come programma**, e poi lo si avvia.

Non richiede permessi di installazione e al primo avvio non ha bisogno della rete. Si monta da solo tramite FUSE; se FUSE manca,
lo si avvia con `./NanoApp-<versione>-x86_64.AppImage --appimage-extract-and-run`.

Per il resto si comporta come lo zip: ogni nuova versione è un nuovo file, e un plugin aggiunto in seguito riceve il proprio
ambiente in `~/.local/share/nanoapp/envs`. A differenza dello zip, però, può creare le icone, come spiegato in
[Le icone](#icons). Anche in questo caso i driver degli strumenti (VISA, GPIB) sono quelli installati sul computer.

## winget, Homebrew e AUR {#managers}

Con un gestore di pacchetti si installa la stessa release contenuta nello zip.

| Sistema | Comando |
|---|---|
| Windows | `winget install kodai2199.NanoApp` |
| macOS | `brew install kodai2199/nanoapp/nanoapp`, poi `nanoapp --shortcuts` per creare l’icona |
| Arch Linux | il pacchetto AUR `nanoapp-bin`, tramite l’helper AUR |

## Il comando nanoapp {#command}

NanoApp ha un comando per il terminale: `nanoapp new`, `nanoapp run`, `nanoapp plugins` e altri; `nanoapp --help` li
elenca. Non si apre alcuna finestra. Come lo si scrive dipende dall’installazione:

| Installata con | Si scrive |
|---|---|
| comando di una riga, installer, Homebrew, AUR | `nanoapp`, in un terminale nuovo |
| winget | in PowerShell, `& "$(Split-Path (Get-Command NanoApp).Source)\python\Scripts\nanoapp.exe"` |
| zip su Windows | `.\python\Scripts\nanoapp.exe`, nella cartella decompressa, o il percorso completo |
| zip su macOS | `./NanoApp.command`, nella cartella decompressa, o il percorso completo |
| zip su Linux | `./nanoapp`, nella cartella decompressa, o il percorso completo |
| AppImage | `./NanoApp-<version>-x86_64.AppImage` |

Su Windows `NanoApp.exe` è il programma con la finestra: in un terminale non stampa nulla, quindi non va usato per i
comandi.

## L’avviso al primo avvio {#warnings}

Installer e zip non sono firmati, perciò la prima volta il sistema chiede una conferma.

- **Windows.** Compare la finestra blu **Windows ha protetto il PC**: premere **Ulteriori informazioni** e poi
  **Esegui comunque**.
- **macOS.** Fare clic destro sul file (oppure clic tenendo premuto <kbd>Ctrl</kbd>), scegliere **Apri** e confermare. Chi
  installa con Homebrew non riceve questa richiesta.
- **Linux.** Di solito il sistema non chiede nulla. Se il file non parte, lo si rende eseguibile (`chmod +x install-nanoapp.sh`)
  oppure lo si esegue con `sh`. Anche il file AppImage va reso eseguibile con `chmod +x`.

## Le icone {#icons}

La riga di installazione crea l’icona da sola. Per ricrearla, oppure dopo un’installazione fatta in un altro modo, ci sono due
strade:

- eseguire `nanoapp --shortcuts` in un terminale;
- aprire le [Impostazioni](settings.md#settings), scegliere **Stato**{.ui} e premere **Crea le icone**{.ui} (maggiori
  dettagli in [Diagnostica](settings.md#doctor)).

L’icona avvia NanoApp senza aprire una finestra di console. Per togliere le icone si usa `nanoapp --shortcuts remove`.

??? note "Dettagli: dove finiscono le icone"
    - In Windows: una voce nel menu Start e un’icona sul desktop.
    - In macOS: un’app in `~/Applications`.
    - In Linux: una voce nel menu delle applicazioni.

    Il file AppImage crea la propria voce di menu con `<l'AppImage> --shortcuts`. Poiché la voce punta a quel file, se lo si
    sposta o lo si rinomina l’icona smette di funzionare e va creata di nuovo.

## Aggiornare {#updating}

Una volta al giorno NanoApp chiede a GitHub se è uscita una release più recente. Se c’è, nella schermata iniziale compare una
riga discreta, **È uscito NanoApp 0.8.0. La versione in uso è la 0.7.0.**, accompagnata da **Aggiorna**{.ui}, **Le novità**{.ui}
e da una crocetta che la nasconde fino alla versione successiva.

Che cosa offre la riga dipende da come è stato installato NanoApp:

| Installato con | Nella schermata iniziale |
|---|---|
| riga di installazione, installer | **Aggiorna**{.ui}, che chiude l’app, installa e riavvia |
| zip, AppImage | **Scarica**{.ui}, che apre la pagina della release |
| winget, Homebrew, AUR | il comando, pronto da copiare |

Se l’aggiornamento non va a buon fine, NanoApp torna alla versione precedente e **Mostra il registro**{.ui} ne spiega il motivo;
la riga di installazione, in ogni caso, ripara sempre l’installazione. Il controllo giornaliero si può disattivare in
[Impostazioni, Aggiornamenti](settings.md#updates), dove **Aggiorna alla 0.8.0** fa la stessa cosa del pulsante. La versione in
uso è indicata anche in **Aiuto**{.ui}.

??? note "Dettagli: quando Aggiorna è disattivato e che cosa chiude"
    **Aggiorna**{.ui} è disattivato finché c’è una misura in corso o una voce in attesa nella coda, perché il riavvio le
    interromperebbe. Negli altri casi NanoApp pone la solita domanda prima di uscire, si chiude, installa la nuova versione e
    riparte.

## Disinstallare {#uninstall}

```sh
nanoapp --shortcuts remove
uv tool uninstall nanoapp
```

Il primo comando toglie le icone, il secondo l’app. La [cartella dei dati](settings.md#data-folder) non viene mai toccata,
quindi utenti, progetti e misure restano dove sono.

??? note "Dettagli: disinstallare secondo il metodo usato"
    - Riga di installazione e installer: i due comandi qui sopra.
    - Zip: basta cancellare la cartella.
    - AppImage: se sono state create le icone, eseguire `<l'AppImage> --shortcuts remove`, poi cancellare il file.
    - winget: `winget uninstall kodai2199.NanoApp`.
    - Homebrew: `brew uninstall nanoapp`.
    - AUR: `pacman -R nanoapp-bin`.
