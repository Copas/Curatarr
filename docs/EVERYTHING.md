# Everything in one go

For someone starting from nothing. One install gives you:

- **Jellyfin**, the app you watch with, on your TV, phone and computer;
- **Curatarr**, where you choose what to watch and see what's on its way;
- **Sonarr**, **Radarr** and **SABnzbd**, which find and download. They come already connected, and you never need to open them.

Already have Jellyfin, Sonarr or Radarr? Keep them, and install just Curatarr: [INSTALL.md](INSTALL.md).

## What you need

- A computer that stays on: Windows 10 or 11, or Linux, with 8 GB of memory or more.
- Somewhere with plenty of room. A film is often 2 to 10 GB, and a season of a show can be 20 GB. A drive in the computer, a USB drive or a network folder all work, as long as it's always connected.
- Two accounts, which usually cost a few dollars a month: a **Usenet provider** and a **search site**. You don't need them yet: Curatarr explains both and asks for them one at a time. [Which ones?](#which-usenet-accounts)
- No VPN, normally. [Why not?](#do-i-need-a-vpn)

## Windows

1. Install **[Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)**, choosing **WSL 2** if it asks. Restart if it says so, start Docker Desktop, and wait until it says *Engine running*. In its Settings → General, switch on **Start Docker Desktop when you sign in**.
2. Open **PowerShell** from the Start menu, paste this, and press Enter:

   ```powershell
   Invoke-WebRequest -UseBasicParsing https://raw.githubusercontent.com/Copas/Curatarr/main/everything/setup.ps1 -OutFile "$env:TEMP\curatarr-setup.ps1"; powershell -ExecutionPolicy Bypass -File "$env:TEMP\curatarr-setup.ps1"
   ```

3. It asks where to keep your films and shows. Type a folder, such as `D:\Media`, or a network folder, such as `\\nas\media`.
4. The first time takes a while. Then Curatarr opens in your browser. Choose a name and a password, and answer its questions, one a page.

If Windows asks whether to let Docker through the firewall, say yes for **private networks**, so your TV can reach Jellyfin.

## Linux

Docker Engine with the Compose plugin. In a new folder:

```bash
curl -fsSLO https://raw.githubusercontent.com/Copas/Curatarr/main/everything/compose.yaml
printf 'MEDIA=%s\nPUID=%s\nPGID=%s\nTZ=%s\n' /path/to/media "$(id -u)" "$(id -g)" "$(cat /etc/timezone)" > .env
docker compose up -d --build
```

`/path/to/media` is the folder for your films and shows; it can be on any drive or network mount your account can write to. Then open `http://<this-computer>:8787`.

## Which Usenet accounts?

You need one provider, which stores the files, and one search site, which knows which files are what. These are a few to start with; there are many others, and you can use any you like.

Providers:

- **[Usenet.Farm](https://usenet.farm/)**: A free 10 GB trial that asks for no payment details, so it's an easy way to see whether this is for you.
- **[Newshosting](https://www.newshosting.com/)**: Files go back about 18 years. Its cheapest plan has a limit, so look for the one that says unlimited.
- **[Eweka](https://www.eweka.nl/en)**: Dutch, and priced in euros. Files go back about 18 years, and downloads have no limit.

Search sites:

- **[NZBFinder](https://nzbfinder.ws/register)**: Paid by the year. The basic plan is plenty for one home.
- **[NZBPlanet](https://nzbplanet.net/register)**: Free to join and look around. Downloading takes a paid membership.

Checked 30 December 2026. Curatarr isn't connected with any of them and gets nothing if you join. Prices change often, so look around before paying. Not everything on Usenet is free to copy: what you download, and whether that's allowed where you live, is up to you.

## Do I need a VPN?

Not normally. Your connection to the provider is encrypted, and you aren't sharing files with other people. Your provider still knows who you are, and your internet company can see that you use it. A VPN is an optional extra, and doesn't change what you're allowed to download.

Watching away from home is different: see [Good to know](#good-to-know).

## Watching on a TV or phone

Install the **Jellyfin** app there. It asks for a server: `http://<your-computer>:8096`, with your computer's number on your network (on Windows, `ipconfig` shows it as *IPv4 Address*). Sign in with the name and password you chose.

To let others in, give each their own account in Jellyfin: Dashboard → Users.

## Good to know

- **Do the first page soon.** Until you choose a name, anyone on your home network could choose one first.
- **Home network only.** Don't open these ports on your router. For watching away from home, use a VPN such as Tailscale.
- **Network folders.** The name and password for one are kept in the `.env` file on your computer. Give the network drive a fixed address in your router, as the install remembers it by its number.
- **Skip buttons, chapters, subtitles and bad-file checks** are ready to use, and off until you choose them on Curatarr's **Care** page. Skip Intro and Skip Credits come with Smart Chapters. They work through each file's sound and picture, which keeps a computer without an [NVIDIA card](#with-an-nvidia-card) busy for a long time; Curatarr stops while someone is watching. Smart Chapters and subtitles want 16 GB of memory in the computer.
- **Jellyfin restarts once by itself**, about ten minutes after you start, when nobody is watching. That loads Curatarr's plugin, which brings the skip buttons and lets Curatarr handle a delete made in Jellyfin.
- **Where things are.** Films and shows are in the folder you chose, under `media`; downloads pass through `usenet` beside it. Settings are in Docker, not in that folder.

## With an NVIDIA card

Making subtitles and chapters is many times faster on one. Two small files in the folder with `compose.yaml` hand it to Curatarr:

1. Add this line to `.env`:

   ```
   EXTRAS=chapters-gpu
   ```

2. Make a file called `compose.override.yaml` with this in it:

   ```yaml
   services:
     worker:
       deploy:
         resources:
           reservations:
             devices:
               - driver: nvidia
                 count: 1
                 capabilities: [gpu]
   ```

3. Run `docker compose up -d --build` there. On Linux, install the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) first; on Windows, an up-to-date NVIDIA driver is enough.

## Named chapters

Chapters are numbered (*Chapter 1, 2…*) unless a language model names them. For names, install [Ollama](https://ollama.com/download) on the same computer, run `ollama pull qwen3:8b`, and choose that model in Settings → Care → Chapters. Curatarr already looks for Ollama there. On Linux, Ollama has to accept connections from Docker: set `OLLAMA_HOST=0.0.0.0` for its service, and keep port 11434 closed to other computers in your firewall.

## Later

Run these in the folder with `compose.yaml` (on Windows, `cd ~\Curatarr` first).

| To | Do |
|---|---|
| Keep films somewhere else | Move the files, then run the setup again (Windows) or change `MEDIA` in `.env` and run `docker compose up -d` |
| Update everything | `docker compose pull --ignore-buildable`, then `docker compose up -d --build` |
| Stop, and start again | `docker compose stop`, `docker compose start` |
| See what's wrong | `docker compose ps`, and `docker compose logs --tail 50` |

Never add `--volumes` or `-v` to `docker compose down`: that deletes every setting. Your films and shows would stay.
