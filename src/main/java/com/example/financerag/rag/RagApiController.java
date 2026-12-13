package com.example.financerag.rag;

import com.example.financerag.common.ApiErrorResponse;
import com.example.financerag.query.QueryHistoryResponse;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/api")
public class RagApiController {

    private final RagService ragService;

    public RagApiController(RagService ragService) {
        this.ragService = ragService;
    }

    // Avoid logging parser errors that may contain fragments of a private request.
    @ExceptionHandler(HttpMessageNotReadableException.class)
    @ResponseStatus(HttpStatus.BAD_REQUEST)
    public ApiErrorResponse invalidBody() {
        return ApiErrorResponse.of("상담 요청 형식이 올바르지 않습니다.", HttpStatus.BAD_REQUEST.value());
    }

    @PostMapping("/ask")
    public RagAnswerResponse ask(@Valid @RequestBody RagQuestionRequest request, HttpServletResponse response) {
        if (request.getTabState() != null) {
            response.setHeader("Cache-Control", "no-store");
        }
        return ragService.ask(request);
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
