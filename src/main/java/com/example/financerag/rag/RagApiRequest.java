package com.example.financerag.rag;

import com.fasterxml.jackson.annotation.JsonInclude;

import java.util.List;

@JsonInclude(JsonInclude.Include.NON_NULL)
public record RagApiRequest(String question, String bank, String sessionId, List<RagChatMessage> history, String tabState) {
    static RagApiRequest from(RagQuestionRequest request) {
        return new RagApiRequest(request.getQuestion(), request.getBank(), request.getSessionId(),
                request.getTabState() == null ? request.getHistory() : null, request.getTabState());
    }
}
