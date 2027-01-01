"""Functional API checks for SENTINEL dependency upgrades, using synthetic data."""
from datetime import datetime, timedelta, timezone
from importlib.metadata import version
import io
import unittest

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.x509.oid import NameOID
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError


class SentinelDependencyTests(unittest.TestCase):
    def test_exact_target_versions(self):
        for name, expected in [('Pillow', '13.0.0'), ('pypdf', '6.21.4'),
                               ('cryptography', '50.0.0'), ('PyInstaller', '6.22.3')]:
            self.assertEqual(version(name), expected)

    def test_pdf_roundtrip_and_malformed_input(self):
        writer = PdfWriter()
        writer.add_blank_page(width=72, height=144)
        stream = io.BytesIO()
        writer.write(stream)
        self.assertEqual(len(PdfReader(io.BytesIO(stream.getvalue())).pages), 1)
        with self.assertRaises(PdfReadError):
            PdfReader(io.BytesIO(b'not a PDF'))

    def test_vault_portable_api_roundtrip(self):
        key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=b'fixture salt data',
                         iterations=1000).derive(b'synthetic-fixture-passphrase')
        aes = AESGCM(key)
        nonce = b'fixture-1234'
        ciphertext = aes.encrypt(nonce, b'synthetic fixture payload', b'fixture-v1')
        self.assertEqual(aes.decrypt(nonce, ciphertext, b'fixture-v1'), b'synthetic fixture payload')

    def test_gateway_x509_api_roundtrip(self):
        key = ec.generate_private_key(ec.SECP256R1())
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'fixture.local')])
        now = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now).not_valid_after(now + timedelta(days=1))
                .sign(key, hashes.SHA256()))
        restored = x509.load_pem_x509_certificate(cert.public_bytes(serialization.Encoding.PEM))
        self.assertEqual(restored.subject, subject)


if __name__ == '__main__':
    unittest.main()
