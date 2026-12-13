package com.example.financerag.rag;

import com.example.financerag.query.QueryHistoryResponse;
import org.springframework.context.annotation.Profile;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@Profile("!public")
@RestController
@RequestMapping("/api")
public class HistoryApiController {
    private final RagService ragService;

    public HistoryApiController(RagService ragService) {
        this.ragService = ragService;
    }

    @GetMapping("/histories")
    public List<QueryHistoryResponse> histories() {
        return ragService.recentHistories();
    }

    @GetMapping("/histories/{historyId}/evidence")
    public RagEvidenceResponse evidence(@PathVariable Long historyId, @RequestParam(required = false) String bank) {
        return ragService.evidence(historyId, bank);
    }
}
