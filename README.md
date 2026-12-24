# Repositorio automatizado de extensiones (Mihon / Keiyoushi / Suwayomi)

Archivos listos para copiar en tu **fork de `keiyoushi/extensions-source`** y publicar los APK en la
rama `repo` del **mismo repositorio**, servidos por GitHub Pages.

```
.github/workflows/build_push.yml   -> compila, firma, genera índices y hace push a "repo"
.github/scripts/publish-repo.py    -> copia APK/JAR/iconos y genera index.pb, index.json,
                                      index.min.json, repo.json e index.html
tools/generate-signing-key.ps1     -> genera release.jks + Base64 correcto en Windows
```

## Correcciones frente a la guía original

| Punto | Corrección |
| --- | --- |
| PowerShell Base64 | `Out-File` guarda **UTF-16LE** en Windows PowerShell 5.1 y añade salto de línea; usar `Set-Content -NoNewline -Encoding ascii`. |
| URL de publicación | `https://<usuario>.github.io/<repositorio>/index.min.json` (la guía tenía los marcadores vacíos). |
| Formato actual de Mihon | Mihon 0.20.1+ / Keiyoushi usan **`index.pb`** (protobuf comprimido con gzip) y verifica la huella de la clave de firma (`signingKey`). `index.min.json` sigue siendo el formato legacy para Suwayomi y Mihon antiguos. Este workflow genera **ambos**. |
| Dos repositorios | Keiyoushi separa código (`extensions-source`) de distribución (`extensions`). Para un fork personal, esta configuración publica en la rama `repo` del mismo fork y no necesita un segundo repositorio ni `BOT_PAT`. |
| Versión de Java | El `JAVA_VERSION: '25'` del workflow es el que usa Keiyoushi hoy; si tu fork está en un commit anterior, cámbialo a `17` o `21`. |
| Actions en forks | GitHub deshabilita Actions al hacer fork: hay que activarlas en **Actions > Enable workflows**. |

## 1. Preparar el fork

1. Haz fork de `keiyoushi/extensions-source` (o del fork base que uses).
2. **Actions > Enable workflows** (si está deshabilitado).
3. **Settings > Actions > General > Workflow permissions**: marca **Read and write permissions** y guarda.
4. Copia `.github/workflows/build_push.yml` y `.github/scripts/publish-repo.py` en tu fork.
   Esto reemplaza el `build_push.yml` original (que publica en `keiyoushi/extensions` con `BOT_PAT`).
5. Haz commit y push a `main`. La rama `repo` se creará automáticamente en el primer run si no existe.

## 2. Generar el keystore

En Windows (con JDK instalado) puedes usar el script incluido:

```powershell
.\tools\generate-signing-key.ps1
```

O manualmente:

```powershell
keytool -genkeypair -v -keystore release.jks -alias extension-key -keyalg RSA -keysize 2048 -validity 10000
[Convert]::ToBase64String([IO.File]::ReadAllBytes("release.jks")) |
    Set-Content -NoNewline -Encoding ascii release.jks.b64
```

En Linux/macOS:

```bash
keytool -genkeypair -v -keystore release.jks -alias extension-key -keyalg RSA -keysize 2048 -validity 10000
base64 -w 0 release.jks > release.jks.b64
```

Guarda `release.jks` y las contraseñas fuera del repositorio. **No subas el `.jks` ni el `.b64`.**
Si pierdes este keystore, no podrás actualizar las extensiones ya instaladas con esa firma.

## 3. Configurar los Secrets

**Settings > Secrets and variables > Actions > New repository secret:**

| Secreto | Valor |
| --- | --- |
| `SIGNING_KEY` | Contenido de `release.jks.b64` en una sola línea, sin espacios ni saltos |
| `KEY_STORE_PASSWORD` | Contraseña del keystore |
| `ALIAS` | Alias de la clave (por defecto `extension-key`) |
| `KEY_PASSWORD` | Contraseña de la clave |

## 4. Ejecutar el workflow

- Automático: al hacer push a `main`.
- Manual: **Actions > Build & Publish Extensions > Run workflow**.

El workflow:
1. Decodifica `SIGNING_KEY` a `signingkey.jks` temporal y exporta el certificado DER.
2. Compila todos los módulos de `src/<idioma>/<fuente>/` con `./gradlew :...:assembleRelease`,
   pasando `ALIAS`, `KEY_STORE_PASSWORD` y `KEY_PASSWORD` como variables de entorno (las que lee
   `ExtensionPlugin.kt` de Keiyoushi).
3. Copia los APK/JAR firmados y los iconos a `repo/`, genera `index.pb`, `index.json`,
   `index.min.json`, `repo.json` e `index.html` (la huella `signingKey` se calcula como SHA-256
   del certificado X.509 en DER, tal como comprueba Mihon).
4. Hace commit y push a la rama `repo`, y borra el keystore temporal.

## 5. Publicar con GitHub Pages

**Settings > Pages > Build and deployment:**
- Source: **Deploy from a branch**
- Branch: **`repo`** / **`(root)`** → Save

Espera un par de minutos y comprueba que responden:

- `https://<usuario>.github.io/<repositorio>/index.pb` (Mihon 0.20.1+ / Keiyoushi)
- `https://<usuario>.github.io/<repositorio>/index.min.json` (Suwayomi / Mihon antiguo)

Si usas un repositorio a nivel de usuario (`<usuario>.github.io`), un dominio propio o una ruta distinta,
crea la variable de repositorio `PAGES_BASE_URL` en **Settings > Secrets and variables > Actions > Variables**
con la URL base sin barra final (por ejemplo `https://<usuario>.github.io` o `https://extensiones.midominio.com`).
Por defecto se usa `https://<usuario>.github.io/<repositorio>`.

## 6. Añadir el repositorio en la app

- **Mihon 0.20.1+**: ajustes > *Tiendas de extensiones* (o *Listados de extensiones*) > `+ Añadir` >
  pega `https://<usuario>.github.io/<repositorio>/index.pb`.
- **Suwayomi / Mihon antiguo**: pega `https://<usuario>.github.io/<repositorio>/index.min.json`.

Tras añadirlo, actualiza la lista de extensiones. Si Mihon rechaza la instalación por clave de firma,
comprueba que `signingKey` en `index.pb`/`index.json` coincide con el SHA-256 del certificado de tus APK
(el workflow lo calcula automáticamente desde `signing-cert.der`).
