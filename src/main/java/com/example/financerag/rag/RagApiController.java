package com.example.financerag.rag;

import com.example.financerag.common.ApiErrorResponse;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import org.springframework.core.env.Environment;
import org.springframework.http.HttpStatus;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api")
public class RagApiController {

    private final RagService ragService;
    private final boolean publicDemo;

    public RagApiController(RagService ragService, Environment environment) {
        this.publicDemo = environment.matchesProfiles("public");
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
        if (publicDemo && (request.getTabState() == null || request.getTabState().length() > 524288
                || request.getQuestion().length() > 1200)) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        if (request.getTabState() != null) {
            response.setHeader("Cache-Control", "no-store");
        }
        return ragService.ask(request);
    }
}
