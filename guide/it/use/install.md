# Installare e aggiornare

!!! abstract "In breve"
    NanoApp si installa nell'account dell'utente: senza diritti di amministratore e senza bisogno di un Python proprio. Sette modi,
    secondo come si preferisce installare e aggiornare:

    | Metodo | Sistemi | Aggiornamento |
    |---|---|---|
    | [Riga di installazione](#one-line): un comando in un terminale | Windows, macOS, Linux | dall'app, **Aggiorna**{.ui} |
    | [Installatore](#installer): scaricare e fare doppio clic | Windows, macOS, Linux | dall'app, **Aggiorna**{.ui} |
    | [winget](#managers) | Windows | `winget upgrade kodai2199.NanoApp` |
    | [Homebrew](#managers) | macOS | `brew upgrade nanoapp` |
    | [AUR](#managers), `nanoapp-bin` | Arch Linux | l'helper AUR |
    | [Zip portatile](#zip): estrarre e avviare, nulla da installare | Windows, macOS, Linux | scaricare il nuovo zip |
    | [AppImage](#appimage): un solo file, nulla da installare | Linux | scaricare il nuovo AppImage |

## La riga di installazione {#one-line}

Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.ps1 | iex"
```

macOS e Linux:

```sh
curl -LsSf https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.sh | sh
```

Installa uv se il computer non l'ha, poi l'ultima release con un Python proprio, crea l'icona e avvia NanoApp. Rieseguita,
ripara un'installazione rotta o aggiorna una vecchia.

Per un'altra versione, indicarla prima. Windows: `$env:NANOAPP_VERSION = "0.7.0"`, poi la riga. macOS e Linux:
`curl -LsSf <indirizzo> | NANOAPP_VERSION=0.7.0 sh`.

??? note "Dettagli: che cosa stampa la riga, e gli interruttori"
    Una riga per passaggio; al primo errore dice quale passaggio, perché, e la riga da eseguire di nuovo.

    1. uv 0.9 o successivo: quello già nel percorso, altrimenti l'installatore di uv, che scrive solo nelle cartelle dell'utente.
    2. La versione: `NANOAPP_VERSION`, oppure l'ultima release. Mai il lavoro in corso.
    3. L'elenco dei pacchetti compilati della release e le versioni con cui è stata collaudata.
    4. NanoApp, installato con un Python proprio.
    5. L'icona (vedi [Le icone](#icons)).
    6. L'avvio di NanoApp.

    `NANOAPP_NO_SHORTCUTS=1` salta l'icona e `NANOAPP_NO_START=1` l'avvio, utili per installare su molti computer. `UV` indica
    l'uv da usare.

## Un installatore con doppio clic {#installer}

La [pagina delle release](https://github.com/kodai2199/nanoapp/releases/latest) ha un file per sistema. Ognuno fa ciò che fa la
riga, per la release da cui viene.

| Sistema | File |
|---|---|
| Windows | `NanoApp-Setup.exe` |
| macOS | `Install-NanoApp-macos.zip`: estrarlo, poi aprire `Install NanoApp.command` |
| Linux | `install-nanoapp.sh`: eseguirlo dal gestore di file, oppure con `sh install-nanoapp.sh` |

I file non sono firmati: vedi [Il primo avvio](#warnings).

## Uno zip da estrarre dove si vuole {#zip}

La pagina delle release ha anche uno zip per sistema: `NanoApp-<versione>-windows.zip`, `-macos.zip` e `-linux.zip`. Si estrae
dove si vuole (una chiavetta USB, una cartella in cui non si può installare nulla) e si avvia:

- Windows: `NanoApp.exe`.
- macOS: `NanoApp.command`.
- Linux: `nanoapp`.

Lo zip porta con sé il proprio Python, NanoApp, uv e i plugin che accompagnano l'app, già preparati, quindi funziona senza rete.
Non crea icone (lo dice **Crea le icone**{.ui} in [Diagnostica](settings.md#doctor)) e tiene le impostazioni nel posto
consueto, non nello zip. Una nuova versione è un nuovo zip: la riga di aggiornamento rimanda al download. Un plugin aggiunto da
Git richiede ancora Git e la rete.

## Un AppImage, su Linux {#appimage}

`NanoApp-<versione>-x86_64.AppImage`, sulla pagina delle release, è lo zip per Linux in un solo file. Va reso eseguibile
(`chmod +x NanoApp-*-x86_64.AppImage`, oppure **Proprietà**, **Consenti l'esecuzione come programma** nel gestore di file) e
avviato.

Non richiede diritti di installazione né la rete al primo avvio. Si monta da sé tramite FUSE; senza FUSE si esegue
`./NanoApp-<versione>-x86_64.AppImage --appimage-extract-and-run`.

Si comporta come lo zip: una nuova versione è un nuovo file, e un plugin aggiunto dopo ha il suo ambiente in
`~/.local/share/nanoapp/envs`. A differenza dello zip, può creare le icone (vedi [Le icone](#icons)). I driver degli strumenti
(VISA, GPIB) vengono dal computer, come con lo zip.

## winget, Homebrew e AUR {#managers}

Un gestore di pacchetti installa la stessa release dello zip.

| Sistema | Comando |
|---|---|
| Windows | `winget install kodai2199.NanoApp` |
| macOS | `brew install kodai2199/nanoapp/nanoapp`, poi `nanoapp --shortcuts` per l'icona |
| Arch Linux | il pacchetto AUR `nanoapp-bin`, con l'helper AUR |

## Il primo avvio {#warnings}

Gli installatori e gli zip non sono firmati, quindi il sistema chiede conferma una volta.

- **Windows.** La finestra blu dice **Windows ha protetto il PC**. Premere **Ulteriori informazioni**, poi **Esegui comunque**.
- **macOS.** Clic destro sul file (o <kbd>Ctrl</kbd> più clic), scegliere **Apri** e confermare. Le installazioni con Homebrew sono escluse.
- **Linux.** La maggior parte dei sistemi non chiede nulla. Se il file non parte, renderlo eseguibile
  (`chmod +x install-nanoapp.sh`) oppure eseguirlo con `sh`. Anche l'AppImage richiede `chmod +x`.

## Le icone {#icons}

La riga di installazione crea l'icona. Per ricrearla, o dopo un'installazione in altro modo:

- eseguire `nanoapp --shortcuts` in un terminale, oppure
- aprire le [Impostazioni](settings.md#settings), scegliere **Diagnostica**{.ui} e premere **Crea le icone**{.ui} (vedi [Diagnostica](settings.md#doctor)).

L'icona avvia NanoApp senza finestra di console. `nanoapp --shortcuts remove` toglie le icone.

??? note "Dettagli: dove vanno le icone nei vari sistemi"
    - Windows: una voce nel menu Start e un'icona sul desktop.
    - macOS: un'app in `~/Applications`.
    - Linux: una voce nel menu delle applicazioni.

    L'AppImage scrive la propria voce di menu con `<l'AppImage> --shortcuts`; la voce punta a quel file, quindi spostarlo o
    rinominarlo rompe l'icona: crearle di nuovo.

## Aggiornare {#updating}

Una volta al giorno NanoApp chiede a GitHub se è uscita una release più recente. In tal caso una riga discreta nella schermata
iniziale dice **È uscito NanoApp 0.8.0. La versione in uso è la 0.7.0.**, con **Aggiorna**{.ui}, **Le novità**{.ui} e una croce che nasconde la
riga fino alla versione successiva.

Che cosa offre la riga dipende dall'installazione:

| Installato con | La schermata iniziale offre |
|---|---|
| riga di installazione, installatore | **Aggiorna**{.ui}: chiude, installa, riavvia |
| zip, AppImage | **Scarica**{.ui}: la pagina della release |
| winget, Homebrew, AUR | il comando, pronto da copiare |

Un aggiornamento fallito rimette la versione precedente; **Mostra il registro**{.ui} ne dice il motivo. La riga di installazione ripara
sempre. Il controllo si spegne in [Impostazioni, Aggiornamenti](settings.md#updates), dove **Aggiorna alla 0.8.0** fa come il pulsante.
**Aiuto**{.ui} mostra la versione in uso.

??? note "Dettagli: quando Aggiorna è spento, e che cosa chiude"
    **Aggiorna**{.ui} è spento finché una misura è in corso o ci sono voci in attesa nella coda, perché il riavvio le interromperebbe.
    Altrimenti NanoApp pone la consueta domanda di uscita, si chiude, installa la nuova versione e riparte.

## Disinstallare {#uninstall}

```sh
nanoapp --shortcuts remove
uv tool uninstall nanoapp
```

Il primo comando toglie le icone, il secondo l'app. La [cartella dei dati](settings.md#data-folder) non viene mai toccata: utenti,
progetti e misure restano dove sono.

??? note "Dettagli: disinstallare con ciascun metodo"
    - Riga di installazione, installatore: i due comandi sopra.
    - Zip: cancellare la cartella.
    - AppImage: eseguire `<l'AppImage> --shortcuts remove` se sono state create le icone, poi cancellare il file.
    - winget: `winget uninstall kodai2199.NanoApp`.
    - Homebrew: `brew uninstall nanoapp`.
    - AUR: `pacman -R nanoapp-bin`.
