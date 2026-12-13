package com.example.financerag.rag;

import com.fasterxml.jackson.annotation.JsonIgnore;
import com.fasterxml.jackson.databind.annotation.JsonDeserialize;
import jakarta.validation.constraints.AssertTrue;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;

import java.util.List;

public class RagQuestionRequest {

    @NotBlank
    private String question;

    @NotBlank
    @Pattern(regexp = "BNK부산은행|BNK경남은행", message = "상담할 은행을 선택해 주세요.")
    private String bank;

    @Pattern(regexp = "(?i)[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
            message = "상담 세션 ID는 UUID 형식이어야 합니다.")
    private String sessionId;

    @JsonDeserialize(using = TabStateDeserializer.class)
    private String tabState;

    private List<RagChatMessage> history = List.of();

    @AssertTrue(message = "탭 상담에는 sessionId가 필요합니다.")
    @JsonIgnore
    public boolean isSessionIdPresentForTab() {
        return tabState == null || sessionId != null;
    }

    public String getTabState() {
        return tabState;
    }

    public void setTabState(String tabState) {
        this.tabState = tabState;
    }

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
