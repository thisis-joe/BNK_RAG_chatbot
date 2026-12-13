package com.example.financerag.rag;

import com.example.financerag.document.FinancialDocument;
import com.example.financerag.document.FinancialDocumentService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.annotation.Transactional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("h2")
@Transactional
class BankScopeTest {
    @Autowired MockMvc mvc;
    @Autowired JdbcTemplate jdbc;
    @Autowired FinancialDocumentService documents;

    @Test
    void bankIsRequiredAndValidated() throws Exception {
        for (String body : new String[]{"{\"question\":\"예금\"}", "{\"question\":\"예금\",\"bank\":\"기타\"}"}) {
            mvc.perform(post("/api/ask").contentType(MediaType.APPLICATION_JSON).content(body))
                    .andExpect(status().isBadRequest());
        }
    }

    @Test
    void rejectsMalformedSessionId() throws Exception {
        mvc.perform(post("/api/ask").contentType(MediaType.APPLICATION_JSON).content("""
                {"bank":"BNK부산은행","question":"안녕","sessionId":"session-123"}
                """)).andExpect(status().isBadRequest());
    }

    @Test
    void fallbackOnlyReturnsSelectedBank() {
        for (String bank : new String[]{"BNK부산은행", "BNK경남은행"}) {
            jdbc.update("""
                    insert into financial_documents (title, category, institution, source, content, created_at)
                    values ('정기예금', '예금', ?, 'BNK 예적금 공시 PDF', '가입기간', current_timestamp)
                    """, bank);
        }
        for (String bank : new String[]{"BNK부산은행", "BNK경남은행"}) {
            assertThat(documents.searchFallback("정기예금", bank))
                    .extracting(FinancialDocument::getInstitution).containsOnly(bank);
        }
    }
}
