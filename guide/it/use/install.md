# Installare e aggiornare

NanoApp si installa con una riga, o con un file su cui fai doppio clic, o da uno zip che estrai dove vuoi (su Linux anche un AppImage). Scegli il modo che
va meglio per quel computer. Nessuno richiede i diritti di amministratore e nessuno cambia niente fuori dalle tue cartelle.

## Una riga {#one-line}

Apri un terminale e incolla la riga per il tuo sistema.

Windows (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.ps1 | iex"
```

macOS e Linux:

```sh
curl -LsSf https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.sh | sh
```

La riga fa cinque cose e stampa una riga per ciascuna:

1. Installa **uv** nelle tue cartelle, se il computer non ce l'ha (con l'installatore di uv stesso; non servono i diritti di
   amministratore).
2. Sceglie la versione: l'ultima release, mai il lavoro in corso.
3. Installa NanoApp con un suo Python. Non ti serve Python sul computer.
4. Crea l'icona (vedi [Le icone](#icons)).
5. Avvia NanoApp.

Se un passo fallisce, la riga dice quale, perché, e la riga da eseguire di nuovo. Eseguire la stessa riga una seconda volta
ripara un'installazione rotta e aggiorna quella vecchia all'ultima release.

Per installare un'altra versione, nominala prima. Windows: `$env:NANOAPP_VERSION = "0.7.0"` e poi la riga. macOS e Linux:
`NANOAPP_VERSION=0.7.0` davanti a `sh`, come in `curl -LsSf <indirizzo> | NANOAPP_VERSION=0.7.0 sh`.

## Un installatore con doppio clic {#installer}

Se preferisci non incollare una riga, la [pagina delle release](https://github.com/kodai2199/nanoapp/releases/latest) ha un file
per ogni sistema. Ognuno fa quello che fa la riga, per la release da cui viene.

| Sistema | File |
|---|---|
| Windows | `NanoApp-Setup.exe` |
| macOS | `Install-NanoApp-macos.zip`: estrailo, poi apri `Install NanoApp.command` |
| Linux | `install-nanoapp.sh`: eseguilo dal gestore file, oppure con `sh install-nanoapp.sh` |

Questi file non sono firmati, quindi il sistema ti chiede una volta di confermare che ti fidi (vedi [Gli avvisi](#warnings)).

## Uno zip da estrarre dove vuoi {#zip}

La pagina delle release ha anche uno zip per ogni sistema: `NanoApp-<versione>-windows.zip`, `-macos.zip` e `-linux.zip`.
Estrailo dove vuoi (una chiavetta USB, una cartella in cui non puoi installare nulla) e avvialo:

- Windows: `NanoApp.exe`.
- macOS: `NanoApp.command`.
- Linux: `nanoapp`.

Lo zip porta con sé il suo Python, NanoApp, uv e i plugin che arrivano con l'app, già preparati, quindi funziona senza rete. Non
crea nessuna icona (**Crea le icone**{.ui} in [Diagnostica](settings.md#doctor) lo dice) e conserva le tue impostazioni nel posto
solito, non nello zip. Una nuova versione è un nuovo zip: la riga dell'aggiornamento nella schermata iniziale rimanda al download
invece di aggiornare sul posto. Un plugin che aggiungi da Git ha ancora bisogno di Git e della rete.

## Un AppImage, per Linux {#appimage}

La pagina delle release ha un altro file per Linux: `NanoApp-<versione>-x86_64.AppImage`. È lo zip per Linux impacchettato in un
solo file. Scaricalo, rendilo eseguibile (`chmod +x NanoApp-*-x86_64.AppImage`, oppure **Proprietà**, poi **Consenti l'esecuzione
come programma** nel gestore file) e fai doppio clic, o eseguilo.

Non servono i diritti per installare né la rete al primo avvio: dentro ci sono Python, NanoApp e gli ambienti dei plugin che
arrivano con l'app. Si monta da solo con FUSE, che la maggior parte dei desktop ha. Senza FUSE, esegui
`./NanoApp-<versione>-x86_64.AppImage --appimage-extract-and-run`.

Si comporta come lo zip: una nuova versione è un nuovo file, da prendere nella pagina delle release (la riga dell'aggiornamento
rimanda lì), e un plugin che aggiungi dopo ha il suo ambiente in `~/.local/share/nanoapp/envs`. A differenza dello zip, può creare
le icone (vedi [Le icone](#icons)). I driver degli strumenti (VISA, GPIB) vengono dal computer, come con lo zip.

## winget, Homebrew e AUR {#managers}

Se usi un gestore di pacchetti, installa la stessa release dello zip:

| Sistema | Comando |
|---|---|
| Windows | `winget install kodai2199.NanoApp` |
| macOS | `brew install kodai2199/nanoapp/nanoapp`, poi `nanoapp --shortcuts` per l'icona |
| Arch Linux | il pacchetto AUR `nanoapp-bin`, con il tuo helper AUR |

Su Windows, winget prende ogni nuova versione dopo la revisione di Microsoft, di solito entro pochi giorni. Su macOS
un'installazione con Homebrew non è messa in quarantena, quindi macOS non avvisa.

## Gli avvisi {#warnings}

Gli installatori e gli zip non sono firmati, quindi il sistema può fermarti la prima volta. È normale e succede una volta sola.

- **Windows.** Una finestra blu dice **Windows ha protetto il PC**. Premi **Ulteriori informazioni**, poi **Esegui comunque**.
  (In inglese: **Windows protected your PC**, **More info**, **Run anyway**.)
- **macOS.** Un file scaricato non si apre con il doppio clic. Fai clic destro (oppure tieni premuto <kbd>Ctrl</kbd> e fai clic),
  scegli **Apri** e conferma nella finestra che compare.
- **Linux.** La maggior parte dei sistemi non chiede niente. Se il file non parte, rendilo eseguibile
  (`chmod +x install-nanoapp.sh`) oppure eseguilo con `sh`. Anche l'AppImage vuole `chmod +x`.

## Le icone {#icons}

La riga di installazione crea l'icona per te. Per crearla di nuovo, o se hai installato con `winget`, `brew` o in un altro modo:

- esegui `nanoapp --shortcuts` in un terminale, oppure
- apri le [Impostazioni](settings.md#settings), scegli **Diagnostica**{.ui} e premi **Crea le icone**{.ui} (vedi
  [Diagnostica](settings.md#doctor)).

L'icona è una voce nel menu Start e un'icona sul desktop in Windows, un'app in `~/Applications` in macOS e una voce nel menu delle
applicazioni in Linux. Avvia NanoApp senza finestra di console. `nanoapp --shortcuts remove` toglie le icone.

Anche l'AppImage crea la sua icona: `<l'AppImage> --shortcuts` scrive una voce di menu che avvia quel file .AppImage. Se sposti o
rinomini il file, l'icona smette di funzionare: crea di nuovo le icone.

## Aggiornare {#updating}

Una volta al giorno NanoApp chiede a GitHub se è uscita una release più nuova. Se sì, una riga discreta nella schermata iniziale
dice **È uscito NanoApp 0.8.0. Hai la versione 0.7.0.** (i numeri sono le versioni), con **Aggiorna**{.ui}, **Le novità**{.ui} e
una croce che nasconde la riga fino alla versione dopo.

Premi **Aggiorna**{.ui}. È spento finché una misura è in corso o ci sono voci in attesa nella coda, perché l'aggiornamento le
interromperebbe. Altrimenti NanoApp fa la solita domanda di uscita, si chiude, installa la nuova versione e la riavvia.
**Aggiorna alla 0.8.0** in [Impostazioni, Aggiornamenti](settings.md#updates) fa lo stesso.

Che cosa mostra la riga dipende da come hai installato:

- Installato con la riga o con un installatore: **Aggiorna**{.ui}, come sopra.
- Installato da uno zip, o come AppImage: **Scarica**{.ui}, che apre la pagina della release. Estrai il nuovo zip, o scarica il
  nuovo AppImage, e usa quello da allora in poi.
- Installato con un gestore di pacchetti: il comando da eseguire (`winget upgrade kodai2199.NanoApp`, `brew upgrade nanoapp`, o il tuo
  helper AUR su `nanoapp-bin`), in un riquadro che puoi copiare.

Se un aggiornamento non riesce, NanoApp rimette la versione vecchia e lo dice; **Mostra il registro**{.ui} apre quello che è
successo. La stessa riga di installazione ripara sempre.

Il controllo si può spegnere in [Impostazioni, Aggiornamenti](settings.md#updates). **Aiuto**{.ui} mostra sempre la versione che
hai.

## Disinstallare {#uninstall}

Due comandi, in un terminale:

```sh
nanoapp --shortcuts remove
uv tool uninstall nanoapp
```

Il primo toglie le icone; il secondo toglie l'app. Per uno zip, cancella la cartella; per un AppImage, cancella il file (ed esegui prima `<l'AppImage> --shortcuts remove` se hai creato le icone); per un gestore di pacchetti, usa la sua
disinstallazione (`winget uninstall kodai2199.NanoApp`, `brew uninstall nanoapp`, `pacman -R nanoapp-bin`).

La tua [cartella dei dati](settings.md#data-folder) non viene mai toccata: utenti, progetti e misure restano dove sono.
