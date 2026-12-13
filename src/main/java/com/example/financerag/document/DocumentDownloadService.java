package com.example.financerag.document;

import com.example.financerag.common.ResourceNotFoundException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.core.io.ClassPathResource;
import org.springframework.core.io.Resource;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.text.Normalizer;
import java.util.HexFormat;
import java.util.Properties;

@Service
public class DocumentDownloadService {

    private final FinancialDocumentRepository documentRepository;
    private final Path rawPdfDirectory;
    private final Path syncedDirectory;
    private final Properties demoHashes = new Properties();

    public DocumentDownloadService(
            FinancialDocumentRepository documentRepository,
            @Value("${documents.raw-pdf-dir:data/raw/busanbank/product-disclosure/deposit/installment}") String rawPdfDirectory,
            @Value("${BNK_PDF_DIR:data/raw/bnk}") String syncedDirectory
    ) throws IOException {
        this.syncedDirectory = Path.of(syncedDirectory);
        this.documentRepository = documentRepository;
        this.rawPdfDirectory = Path.of(rawPdfDirectory);
        var hashes = new ClassPathResource("busan-demo-sha256.properties");
        try (var reader = new InputStreamReader(hashes.getInputStream(), StandardCharsets.UTF_8)) {
            demoHashes.load(reader);
        }
    }

    public ResponseEntity<Resource> download(Long documentId, String bank) {
        // Archived IDs remain valid for historical answers. Never substitute a newer file.
        DisclosurePage page = documentRepository.findById(documentId)
                .flatMap(document -> DisclosurePage.read(document, bank))
                .orElseThrow(this::unavailable);
        String filename = Normalizer.normalize(page.filename(), Normalizer.Form.NFC);
        String digest = page.digest();
        Path file;
        if (digest == null) {
            digest = demoHashes.getProperty(filename);
            if (digest == null) {
                throw unavailable();
            }
            file = rawPdfDirectory.resolve(filename);
        } else {
            file = syncedDirectory.resolve(digest + ".pdf");
        }

        byte[] bytes = verifiedBytes(file, digest);
        ContentDisposition disposition = ContentDisposition.attachment()
                .filename(filename.replaceAll("[/\\\\\\p{Cntrl}]", "_"), StandardCharsets.UTF_8)
                .build();
        return ResponseEntity.ok()
                .contentType(MediaType.APPLICATION_PDF)
                .header(HttpHeaders.CONTENT_DISPOSITION, disposition.toString())
                .body(new ByteArrayResource(bytes));
    }

    private byte[] verifiedBytes(Path file, String expected) {
        if (!Files.isRegularFile(file, LinkOption.NOFOLLOW_LINKS)) {
            throw unavailable();
        }
        try (var stream = Files.newInputStream(file, LinkOption.NOFOLLOW_LINKS)) {
            // Serve the very bytes checked, bounded by the catalog downloader's size limit.
            int limit = 32 * 1024 * 1024;
            byte[] bytes = stream.readNBytes(limit + 1);
            if (bytes.length > limit || !expected.equals(HexFormat.of().formatHex(
                    MessageDigest.getInstance("SHA-256").digest(bytes)))) {
                throw unavailable();
            }
            return bytes;
        } catch (IOException e) {
            throw unavailable();
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    private ResourceNotFoundException unavailable() {
        return new ResourceNotFoundException("선택한 은행의 원본 PDF를 확인할 수 없습니다.");
    }
}
