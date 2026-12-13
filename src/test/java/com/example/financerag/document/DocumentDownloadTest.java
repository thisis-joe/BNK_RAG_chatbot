package com.example.financerag.document;

import com.example.financerag.common.ApiExceptionHandler;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.Optional;

import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class DocumentDownloadTest {
    private static final String URL = "/api/documents/7/download";
    private static final String BANK = "BNK경남은행";
    private static final byte[] PDF = "%PDF-1.7\n%%EOF".getBytes();
    private final FinancialDocument document = mock(FinancialDocument.class);
    @TempDir Path directory;
    private Path file;
    private MockMvc mvc;

    @BeforeEach
    void setup() throws Exception {
        var repository = mock(FinancialDocumentRepository.class);
        when(repository.findById(7L)).thenReturn(Optional.of(document));
        String digest = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(PDF));
        file = Files.write(directory.resolve(digest + ".pdf"), PDF);
        when(document.getSource()).thenReturn(DisclosurePage.LIVE);
        when(document.getProductName()).thenReturn("정기예금");
        when(document.getInstitution()).thenReturn(BANK);
        when(document.getContent()).thenReturn("""
                [출처파일] 정기예금.pdf
                [SHA256] %s
                [상품명] 정기예금
                [페이지] 2

                일부 인출
                """.formatted(digest));
        var service = new DocumentDownloadService(repository,
                "data/raw/busanbank/product-disclosure/deposit/installment", directory.toString());
        mvc = MockMvcBuilders.standaloneSetup(new DocumentDownloadController(service))
                .setControllerAdvice(new ApiExceptionHandler()).build();
    }

    @Test
    void onlyServesTheSelectedBanksExactVersion() throws Exception {
        mvc.perform(get(URL)).andExpect(status().isBadRequest());
        mvc.perform(get(URL).param("bank", "BNK부산은행")).andExpect(status().isNotFound());
        for (String source : new String[]{DisclosurePage.LIVE, DisclosurePage.ARCHIVED}) {
            when(document.getSource()).thenReturn(source);
            mvc.perform(get(URL).param("bank", BANK)).andExpect(status().isOk())
                    .andExpect(content().contentType(MediaType.APPLICATION_PDF))
                    .andExpect(content().bytes(PDF));
        }
        Files.writeString(file, "different file");
        mvc.perform(get(URL).param("bank", BANK)).andExpect(status().isNotFound());
        Files.delete(file);
        mvc.perform(get(URL).param("bank", BANK)).andExpect(status().isNotFound());
    }

    @Test
    void missingDigestCannotRedirectSyncedDocumentsToDemoFiles() throws Exception {
        when(document.getInstitution()).thenReturn("BNK부산은행");
        when(document.getContent()).thenReturn("""
                [출처파일] 적립식 예금 약관.pdf
                [상품명] 정기예금
                [페이지] 1

                문구
                """);
        mvc.perform(get(URL).param("bank", "BNK부산은행")).andExpect(status().isNotFound());
        when(document.getSource()).thenReturn(DisclosurePage.DEMO);
        mvc.perform(get(URL).param("bank", "BNK부산은행")).andExpect(status().isOk());
    }
}
