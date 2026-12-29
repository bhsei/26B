# AAC Board mobile app

The mobile client of the Context-aware AAC Board, for Android and iPhone. It follows
the steps and the style of the web page and uses the same API and accounts.

Built with Expo SDK 58 (React Native, TypeScript). It runs inside the free Expo Go app,
so no Android Studio, Xcode or store account is needed. It is not packaged for a store.

## Run it on a phone

You need Node.js 22.13 or newer, the backend set up as in the [main README](../../README.md),
and [Expo Go for SDK 58](https://expo.dev/go) on the phone. The phone and the computer must
be on the same network.

1. Start the backend from the repository root. `0.0.0.0` lets the phone reach it:

   ```powershell
   .venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

2. In a second terminal, start the app:

   ```powershell
   cd src\mobile
   npm ci
   npx expo start
   ```

3. Scan the QR code with Expo Go (Android) or the Camera app (iPhone), then sign in with
   an account made by `python -m app.manage_users create`.

If Windows asks about the firewall, allow Node.js and Python on private networks.
Use this only on a network you trust: the connection is plain HTTP.

## If it does not connect

| Problem | What to do |
| --- | --- |
| The QR code opens nothing | Campus Wi-Fi often blocks traffic between devices. Use a phone hotspot for both. |
| Wrong computer address (VPN, virtual adapters) | Run `$env:REACT_NATIVE_PACKAGER_HOSTNAME="<computer IP>"` before `npx expo start`. |
| The app opens but cannot reach the server | Open `http://<computer IP>:8000/health` in the phone browser. If it fails, check the firewall and `--host 0.0.0.0`. |
| The backend is somewhere else | Run `$env:EXPO_PUBLIC_API_URL="https://..."` before `npx expo start`. |
| You use `npx expo start --tunnel` | The tunnel carries only the app. Set `EXPO_PUBLIC_API_URL` to an address of the backend that the phone can reach. |
| Expo Go says the SDK is not supported | Expo Go must be the SDK 58 version. The stores are [expected to move to SDK 59](https://expo.dev/changelog/sdk-59-beta) in early January 2027. On Android, choose SDK 58 at expo.dev/go. On iPhone, upgrade this project. |
| No sound, or the wrong accent | Turn the volume up and install an English voice in the text-to-speech settings of the phone. |

## Preview in a browser

Useful for layout work. The backend must allow the address of the preview:

```powershell
$env:CORS_ORIGINS='["http://localhost:8081"]'
```

Set it before starting the backend, then run `npm run web` and open <http://localhost:8081>.
The phone app needs no CORS setting.

## Connection to the main project

The app changes nothing in `app/`. It depends on:

- the existing API routes, with the same session cookie and `X-CSRF-Token` header;
- `app/static/feedback.js`, imported directly, so saving and retrying follow the same rules;
- `contextRules` in `app/static/app.js` and `TUTORIAL_STEPS` in `app/static/tutorial.js`,
  copied to `src/tiles.json` and `src/tutorial.json` by a script;
- the ARASAAC pictures, loaded from the server ([sources and licence](../../app/static/symbols/SOURCES.md)).

After the web tiles or the tutorial texts change, run `npm run sync-web`. `npm test` fails
when they differ.

## Tutorial

The tutorial of the web page (REQ-FUNC-015) also opens in the app, the first time an account
signs in on a phone and with **Show tutorial**. The Android back button skips it, like Escape
on the web page. The app keeps one empty file per account, `tutorial-<account id>`, to know
that it was seen. The file has no input or email and is not sent to the server.

## Not checked yet

The app was tested in a browser at phone size with the mock provider. These points need a
real phone: the voice on a phone that is not set to English, sound with the iPhone silent
switch on, camera and gallery, TalkBack and VoiceOver (also in the tutorial), the largest text size, the keyboard
over the text fields, and staying signed in after Expo Go is closed.

## Checks

```powershell
npm run typecheck
npm test
npx expo-doctor
```
