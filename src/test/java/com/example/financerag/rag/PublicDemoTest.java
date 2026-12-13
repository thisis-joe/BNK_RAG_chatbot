package com.example.financerag.rag;

import com.example.financerag.query.QueryHistoryRepository;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles({"h2", "public"})
class PublicDemoTest {
    @Autowired MockMvc mvc;
    @Autowired QueryHistoryRepository histories;
    @MockitoBean RagClient client;

    @Test
    void noHistoryOrFeedbackRoutes() throws Exception {
        for (var path : List.of("/api/histories", "/api/histories/1/evidence", "/api/feedback")) {
            mvc.perform(get(path)).andExpect(status().isNotFound());
        }
        mvc.perform(post("/api/histories/1/feedback")).andExpect(status().isNotFound());
    }

    @Test
    void onlyTabConsultationsReachTheModel() throws Exception {
        long before = histories.count();
        String body = """
                {"bank":"BNK경남은행","question":"안녕","sessionId":"cb8dcae0-04c5-4ab9-be54-50224059d55b"%s}
                """;
        for (var suffix : List.of("", ",\"tabState\":null")) {
            mvc.perform(post("/api/ask").contentType(MediaType.APPLICATION_JSON).content(body.formatted(suffix)))
                    .andExpect(status().isBadRequest());
        }
        verifyNoInteractions(client);
        when(client.ask(any())).thenReturn(new RagAnswerResponse(null, "안녕", "안녕하세요", List.of(), "DIRECT"));
        mvc.perform(post("/api/ask").contentType(MediaType.APPLICATION_JSON)
                        .content(body.formatted(",\"tabState\":\"\"")))
                .andExpect(status().isOk()).andExpect(header().string("Cache-Control", "no-store"));
        assertThat(histories.count()).isEqualTo(before);
    }
}
