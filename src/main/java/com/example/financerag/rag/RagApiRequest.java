package com.example.financerag.rag;

import java.util.List;

public record RagApiRequest(String question, String bank, String sessionId, List<RagChatMessage> history) {
}
