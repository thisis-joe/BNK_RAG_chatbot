package com.example.financerag.rag;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.databind.annotation.JsonDeserialize;

import java.util.List;

public record RagAnswerResponse(
        Long historyId,
        String question,
        String answer,
        List<Citation> citations,
        String status,
        @JsonInclude(JsonInclude.Include.NON_NULL)
        @JsonDeserialize(using = TabStateDeserializer.class) String tabState
) {

    public RagAnswerResponse(Long historyId, String question, String answer, List<Citation> citations, String status) {
        this(historyId, question, answer, citations, status, null);
    }

    public RagAnswerResponse withHistoryId(Long historyId) {
        return new RagAnswerResponse(historyId, question, answer, citations, status, tabState);
    }

    public record Citation(
            Long documentId,
            String title,
            String category,
            String institution,
            String productName,
            String productType,
            String source,
            String sourceUrl,
            double score,
            String snippet
    ) {
    }
}
