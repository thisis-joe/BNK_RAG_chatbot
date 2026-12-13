package com.example.financerag.rag;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;

import java.util.List;

public class RagQuestionRequest {

    @NotBlank
    private String question;

    @NotBlank
    @Pattern(regexp = "BNK부산은행|BNK경남은행", message = "상담할 은행을 선택해 주세요.")
    private String bank;

    private String sessionId;

    private List<RagChatMessage> history = List.of();

    public String getBank() {
        return bank;
    }

    public void setBank(String bank) {
        this.bank = bank;
    }

    public String getQuestion() {
        return question;
    }

    public void setQuestion(String question) {
        this.question = question;
    }

    public String getSessionId() {
        return sessionId;
    }

    public void setSessionId(String sessionId) {
        this.sessionId = sessionId;
    }

    public List<RagChatMessage> getHistory() {
        return history == null ? List.of() : history;
    }

    public void setHistory(List<RagChatMessage> history) {
        this.history = history == null ? List.of() : history;
    }
}
