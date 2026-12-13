package com.example.financerag.rag;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.util.List;
import java.util.Locale;
import java.util.Set;

@Component
public class RagClient {

    private static final Logger log = LoggerFactory.getLogger(RagClient.class);
    private static final Set<String> REQUIRES_CITATIONS = Set.of("OK", "RECOMMENDATION", "LLM_FALLBACK");
    private final RestClient restClient;
    private final CitationVerifier verifier;

    public RagClient(RestClient ragRestClient, CitationVerifier verifier) {
        this.restClient = ragRestClient;
        this.verifier = verifier;
    }

    public RagAnswerResponse ask(RagQuestionRequest request) {
        String question = request.getQuestion();
        String bank = request.getBank();
        if (mentionsOtherBank(question, bank)) {
            return new RagAnswerResponse(null, question,
                    bank + " 예적금 공시만 조회할 수 있습니다. 다른 은행을 조회하려면 은행을 변경해 주세요.",
                    List.of(), "DIRECT");
        }
        try {
            RagAnswerResponse response = restClient.post()
                    .uri("/ask")
                    .contentType(MediaType.APPLICATION_JSON)
                    .body(RagApiRequest.from(request))
                    .retrieve()
                    .body(RagAnswerResponse.class);

            if (response == null || response.citations() == null || response.status() == null
                    || response.status().isBlank() || response.status().length() > 40
                    || response.answer() == null || response.answer().isBlank()
                    || !question.strip().equals(response.question()) || mentionsOtherBank(response.answer(), bank)
                    || (REQUIRES_CITATIONS.contains(response.status()) && response.citations().isEmpty())
                    || ("RESET".equals(response.status()) && !response.citations().isEmpty())) {
                throw new IllegalArgumentException("상담 응답 형식 또는 범위 불일치");
            }
            var citations = verifier.verify(bank, response.citations());
            String nextState = request.getTabState() != null && !"FALLBACK".equals(response.status())
                    && !"RESET".equals(response.status()) && response.tabState() != null && !response.tabState().isBlank()
                    ? response.tabState() : null;
            return new RagAnswerResponse(null, question, response.answer(), citations, response.status(), nextState);
        } catch (RuntimeException e) {
            // No claim-to-citation mapping is available to safely keep part of an invalid response.
            log.warn("RAG response unavailable or unverified ({})", e.getClass().getSimpleName());
            return new RagAnswerResponse(null, question,
                    "지금은 " + bank + " 공시에서 답변을 확인할 수 없어요. 잠시 후 다시 시도해 주세요.",
                    List.of(), "FALLBACK");
        }
    }

    private boolean mentionsOtherBank(String text, String bank) {
        String other = bank.equals("BNK부산은행") ? "경남" : "부산";
        String compact = text.replaceAll("(?U)\\s+", "").toLowerCase(Locale.ROOT);
        return compact.contains(other + "은행") || compact.contains(other + "뱅크") || compact.contains("bnk" + other);
    }
}
