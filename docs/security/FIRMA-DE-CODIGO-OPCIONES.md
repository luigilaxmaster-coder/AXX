# Firma de código para AXX: opciones y costes

Precios y condiciones tomados de páginas oficiales el 21-12-2026. Cambian a menudo; vuelve a mirarlos antes de pagar. Ningún gasto se hace sin la decisión del propietario.

## Lo que la firma hace y no hace

- No quita una detección de Defender ya hecha. Eso lo resuelve el envío a Microsoft.
- Ayuda a los analistas de Microsoft a identificar el origen del programa y a aplicar lo aprendido a versiones siguientes ([Software developer FAQ](https://learn.microsoft.com/en-us/defender-xdr/developer-faq)).
- Permite que la reputación de SmartScreen se acumule en el certificado en lugar de empezar de cero con cada versión. No da confianza inmediata; desde 2024 tampoco los certificados EV ([SmartScreen reputation](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)).
- Con uso solo personal, la instalación en tu PC no necesita firma: SmartScreen revisa archivos descargados y la compilación local no lo es. Smart App Control, si está activado, sí bloquea ejecutables sin firma ni reputación.

## Comparación

| Opción | Coste publicado | ¿Disponible para ti? | Notas |
| --- | --- | --- | --- |
| [Certum Open Source Code Signing en la nube](https://shop.certum.eu/open-source-code-signing-on-simplysign.html) | 49,00 € | Sí, como persona que desarrolla software libre. La página no limita países y remite a un documento de verificación. | Certificado a tu nombre con el prefijo «Open Source Developer». Clave en la nube SimplySign, sin lector. La página no dice la vigencia. |
| [SignPath Foundation](https://signpath.org/terms.html) | Gratis | Posible: AXX es público con licencia MIT y `ai-memory` también es MIT. | Exige publicar el programa ya en la forma que se firma, compilación verificable desde la fuente, aprobación manual de cada versión, MFA en SignPath y GitHub, y una política de firma en la página del proyecto. El certificado lleva el nombre de SignPath Foundation. Choca con tu decisión de no publicar versiones. |
| [SSL.com Individual Validated](https://www.ssl.com/products/software-integrity/code-signing/iv/) | 129 USD al año (1 año); menos por año en plazos largos | Pide documento de identidad oficial; la página no lista países. | Muestra tu nombre verificado. La clave va en YubiKey (+379 USD) o en eSigner, con suscripción aparte cuyo precio no figura en esa página. |
| OV de otras autoridades (DigiCert, Sectigo) | «Normalmente 150–300 USD al año», según [Microsoft](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options) | Sí, en todo el mundo | Misma reputación progresiva que las anteriores. |
| EV | «400 USD o más al año», según Microsoft | Sí | Microsoft dice que pagar EV solo para evitar SmartScreen ya no se justifica. |
| [Azure Artifact Signing](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options) (antes Trusted Signing) | «Aproximadamente 9,99 USD al mes» | No como persona: solo particulares de EE. UU. y Canadá; organizaciones de EE. UU., Canadá, UE y Reino Unido. | Sería la más barata si tuvieras una empresa registrada en esas zonas. |
| Microsoft Store (MSIX) | Gratis | Sí, en todo el mundo | Sin aviso de SmartScreen porque Microsoft firma el paquete, pero exige distribuir por la Store y empaquetar en MSIX. |
| Certificado autofirmado | Gratis | Sí | No da reputación ni cambia lo que hace Defender. Confiar en él exige añadirlo al almacén de Windows, que es un cambio de seguridad del equipo. No recomendado. |

## Recomendación

Para uso personal, no compres nada todavía: la detección de Defender se resuelve con el envío, y SmartScreen no interviene en una compilación local.

Si más adelante quieres firmar, Certum Open Source en la nube es la opción legítima más barata que te corresponde como persona fuera de EE. UU. y Canadá: 49 € y la clave sin hardware. SignPath es gratis, pero solo encaja si decides publicar versiones firmadas desde GitHub.

Firmar después en el proceso de compilación necesitará un cambio en `scripts/build-windows.ps1` y en la verificación de instalación; queda para cuando elijas proveedor.
