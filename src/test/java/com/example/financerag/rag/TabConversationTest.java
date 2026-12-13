package com.example.financerag.rag;

import com.example.financerag.feedback.AnswerFeedbackRepository;
import com.example.financerag.query.QueryHistoryRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.http.MediaType;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("h2")
@Transactional
@ExtendWith(OutputCaptureExtension.class)
class TabConversationTest {
    @Autowired MockMvc mvc;
    @Autowired QueryHistoryRepository histories;
    @Autowired AnswerFeedbackRepository feedback;
    @MockitoBean RagClient client;

    private ResultActions ask(String fields) throws Exception {
        return mvc.perform(post("/api/ask").contentType(MediaType.APPLICATION_JSON)
                .content("{\"bank\":\"BNK부산은행\",\"question\":\"private-question\"" + fields + "}"));
    }

    @Test
    void requiresUuidAndStringForTabRequests() throws Exception {
        ask(",\"tabState\":\"\"").andExpect(status().isBadRequest());
        ask(",\"sessionId\":\"invalid\",\"tabState\":\"token\"").andExpect(status().isBadRequest());
        ask(",\"sessionId\":\"cb8dcae0-04c5-4ab9-be54-50224059d55b\",\"tabState\":123")
                .andExpect(status().isBadRequest());
        verifyNoInteractions(client);
    }

    @Test
    void tabAnswersSkipHistoryFeedbackAndEvidenceLogs(CapturedOutput output) throws Exception {
        long before = histories.count();
        long ratings = feedback.count();
        when(client.ask(any())).thenReturn(new RagAnswerResponse(null, "private-question", "private-answer",
                List.of(), "DIRECT", "private-result"));
        for (String state : List.of("", "private-token")) {
            ask(",\"sessionId\":\"cb8dcae0-04c5-4ab9-be54-50224059d55b\",\"tabState\":\"" + state + "\"")
                    .andExpect(status().isOk())
                    .andExpect(header().string("Cache-Control", "no-store"))
                    .andExpect(jsonPath("$.historyId").doesNotExist())
                    .andExpect(jsonPath("$.tabState").value("private-result"));
        }
        assertThat(histories.count()).isEqualTo(before);
        assertThat(feedback.count()).isEqualTo(ratings);
        assertThat(output.getAll()).doesNotContain("RAG evidence", "private-question", "private-answer",
                "private-token", "private-result");
    }

    @Test
    void missingAndNullStateKeepTheLegacyHistoryApi() throws Exception {
        long before = histories.count();
        when(client.ask(any())).thenReturn(new RagAnswerResponse(null, "legacy", "답변", List.of(), "DIRECT"));
        for (String fields : List.of("", ",\"tabState\":null")) {
            ask(fields).andExpect(status().isOk())
                    .andExpect(jsonPath("$.historyId").isNumber())
                    .andExpect(jsonPath("$.tabState").doesNotHaveJsonPath());
        }
        assertThat(histories.count()).isEqualTo(before + 2);
    }
}
