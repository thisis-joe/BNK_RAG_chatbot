package com.example.financerag.rag;

import com.example.financerag.document.DisclosurePage;
import com.example.financerag.document.FinancialDocument;
import com.example.financerag.document.FinancialDocumentRepository;
import com.example.financerag.rag.RagAnswerResponse.Citation;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.jsonPath;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withServerError;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

class RagClientTest {
    private static final String BANK = "BNK경남은행";
    private static final String OTHER = "BNK부산은행";
    private final FinancialDocumentRepository documents = mock(FinancialDocumentRepository.class);
    private final FinancialDocument doc = mock(FinancialDocument.class);
    private final RagQuestionRequest request = new RagQuestionRequest();
    private final ObjectMapper mapper = new ObjectMapper();
    private final RestClient.Builder builder = RestClient.builder();
    private final MockRestServiceServer python = MockRestServiceServer.bindTo(builder).build();
    private final RagClient client = new RagClient(builder.build(), new CitationVerifier(documents));

    @BeforeEach
    void setUp() {
        request.setQuestion("조건은?");
        request.setBank(BANK);
        request.setSessionId(UUID.randomUUID().toString());
        when(documents.findAllById(List.of(7L))).thenReturn(List.of(doc));
        when(doc.getId()).thenReturn(7L);
        when(doc.getSource()).thenReturn(DisclosurePage.LIVE);
        when(doc.getInstitution()).thenReturn(BANK);
        when(doc.getProductName()).thenReturn("정기예금");
        when(doc.getProductType()).thenReturn("예금");
        when(doc.getContent()).thenReturn("""
                [출처파일] 정기예금 상품설명서.pdf
                [SHA256] %s
                [상품명] 정기예금
                [페이지] 3

                가입 기간    6개월
                다른 항목
                일부 인출
                2회 이내
                만기 월이자
                2.15
                2.15
                """.formatted("a".repeat(64)));
    }

    @Test
    void sendsOnlyTheOpaqueTabStateAndReturnsItAfterVerification() throws Exception {
        request.setHistory(List.of(new RagChatMessage("user", "전송 금지")));
        for (String state : List.of("", "opaque.signature")) {
            request.setTabState(state);
            python.reset();
            var response = new RagAnswerResponse(99L, request.getQuestion(), "답변",
                    List.of(cite("6개월")), "OK", "next.signature");
            python.expect(requestTo("/ask"))
                    .andExpect(jsonPath("$.question").value(request.getQuestion()))
                    .andExpect(jsonPath("$.sessionId").value(request.getSessionId()))
                    .andExpect(jsonPath("$.bank").value(BANK))
                    .andExpect(jsonPath("$.tabState").value(state))
                    .andExpect(jsonPath("$.history").doesNotHaveJsonPath())
                    .andRespond(withSuccess(mapper.writeValueAsString(response), MediaType.APPLICATION_JSON));
            var answer = client.ask(request);
            assertThat(answer.historyId()).isNull();
            assertThat(answer.tabState()).isEqualTo("next.signature");
            assertThat(answer.citations().getFirst().title()).startsWith(BANK);
            python.verify();
        }
    }

    @Test
    void localBankNoticeAndUnavailableServiceDoNotEchoUnverifiedState() {
        request.setTabState("client-supplied");
        request.setQuestion(OTHER + " 예금");
        var notice = client.ask(request);
        assertThat(notice.status()).isEqualTo("DIRECT");
        assertThat(notice.tabState()).isNull();
        request.setQuestion("조건은?");
        python.expect(requestTo("/ask")).andRespond(withServerError());
        var outage = client.ask(request);
        assertWithheld(outage);
        assertThat(outage.tabState()).isNull();
        python.verify();
    }

    @Test
    void neverPublishesStateFromRejectedAnswersOutagesResetsOrLegacyRequests() throws Exception {
        for (var response : List.of(
                new RagAnswerResponse(null, "조건은?", "답변", List.of(cite("12개월")), "OK", "bad"),
                new RagAnswerResponse(null, "조건은?", OTHER, List.of(), "DIRECT", "bad"),
                new RagAnswerResponse(null, "조건은?", "장애", List.of(), "FALLBACK", "bad"),
                new RagAnswerResponse(null, "조건은?", "새 상담", List.of(), "RESET", "bad"),
                new RagAnswerResponse(null, "이전 질문", "답변", List.of(), "DIRECT", "bad"))) {
            request.setTabState("old");
            python.reset();
            python.expect(requestTo("/ask")).andRespond(withSuccess(mapper.writeValueAsString(response), MediaType.APPLICATION_JSON));
            assertThat(client.ask(request).tabState()).isNull();
            python.verify();
        }
        python.reset();
        request.setTabState(null);
        var legacy = new RagAnswerResponse(null, request.getQuestion(), "답변", List.of(), "DIRECT", "unexpected");
        python.expect(requestTo("/ask")).andExpect(jsonPath("$.tabState").doesNotHaveJsonPath())
                .andRespond(withSuccess(mapper.writeValueAsString(legacy), MediaType.APPLICATION_JSON));
        assertThat(client.ask(request).tabState()).isNull();
        python.verify();
    }

    @Test
    void forwardsSessionAndHistoryEvenWhenResetIsRequested() throws Exception {
        request.setQuestion("다시 시작하자");
        request.setHistory(List.of(new RagChatMessage("user", "이전 질문")));
        var reset = new RagAnswerResponse(null, request.getQuestion(), BANK + " 상담을 새로 시작합니다.", List.of(), "RESET");
        python.expect(requestTo("/ask"))
                .andExpect(jsonPath("$.sessionId").value(request.getSessionId()))
                .andExpect(jsonPath("$.bank").value(BANK))
                .andExpect(jsonPath("$.history[0].content").value("이전 질문"))
                .andRespond(withSuccess(mapper.writeValueAsString(reset), MediaType.APPLICATION_JSON));
        assertThat(client.ask(request)).isEqualTo(reset);
        python.verify();
        verifyNoInteractions(documents);
    }

    @Test
    void repeatedTableCellsRemainInSourceOrder() throws Exception {
        var answer = ask("OK", "답변", cite("만기 월이자\n2.15\n2.15"));
        assertThat(answer.citations().getFirst().snippet()).isEqualTo("만기 월이자 2.15 2.15");
    }

    @Test
    void checksEveryPassageAndUsesTheImportedPageAndTitle() throws Exception {
        var answer = ask("OK", "답변", cite("...가입 기간 6개월\n일부 인출 2회 이내...\n가입 기간 6개월"));
        assertThat(answer.status()).isEqualTo("OK");
        assertThat(answer.citations()).singleElement().satisfies(c -> {
            assertThat(c.title()).isEqualTo(BANK + " 정기예금 상품설명서 · 3쪽");
            assertThat(c.snippet()).isEqualTo("가입 기간 6개월\n일부 인출 2회 이내");
        });
    }

    @Test
    void rejectsUnverifiedPassagesEvenAlongsideValidEvidence() throws Exception {
        for (String invalid : List.of("가입 기간 12개월", "가입 기간 6개월\n3회 이내", "  ", "...", "[상품명] 정기예금")) {
            assertWithheld(ask("OK", "답변", cite("가입 기간 6개월"), cite(invalid)));
        }
        assertWithheld(ask("OK", "답변"));
        assertWithheld(ask("OK", OTHER + "의 상품", cite("6개월")));
    }

    @Test
    void blocksMissingArchivedWrongBankAndWrongProductDocuments() throws Exception {
        Citation citation = cite("6개월");
        when(doc.getSource()).thenReturn(DisclosurePage.ARCHIVED);
        assertWithheld(ask("OK", "답변", citation));
        when(doc.getSource()).thenReturn(DisclosurePage.LIVE);
        when(doc.getInstitution()).thenReturn(OTHER);
        assertWithheld(ask("OK", "답변", citation));
        when(doc.getInstitution()).thenReturn(BANK);
        when(doc.getProductName()).thenReturn("정기적금");
        assertWithheld(ask("OK", "답변", citation));
        when(documents.findAllById(List.of(7L))).thenReturn(List.of());
        assertWithheld(ask("OK", "답변", citation));
    }

    @Test
    void noLookupForConversationOrOutage() throws Exception {
        assertThat(ask("DIRECT", "안녕하세요").status()).isEqualTo("DIRECT");
        assertThat(ask("CLARIFY", "어떤 상품인가요?").status()).isEqualTo("CLARIFY");
        python.reset();
        python.expect(requestTo("/ask")).andRespond(withServerError());
        assertWithheld(client.ask(request));
        verifyNoInteractions(documents);
    }

    private Citation cite(String passage) {
        return new Citation(7L, "신뢰할 수 없는 제목", "예금상품", BANK, "정기예금", "예금",
                DisclosurePage.LIVE, null, 0.93, passage);
    }

    private RagAnswerResponse ask(String status, String answer, Citation... citations) throws Exception {
        python.reset();
        var response = new RagAnswerResponse(null, request.getQuestion(), answer, List.of(citations), status);
        python.expect(requestTo("/ask")).andRespond(withSuccess(mapper.writeValueAsString(response), MediaType.APPLICATION_JSON));
        var result = client.ask(request);
        python.verify();
        return result;
    }

    private void assertWithheld(RagAnswerResponse response) {
        assertThat(response.status()).isEqualTo("FALLBACK");
        assertThat(response.citations()).isEmpty();
        assertThat(response.answer()).contains(BANK, "다시 시도").doesNotContain(OTHER, "Python", "Spring", "fallback");
    }
}
