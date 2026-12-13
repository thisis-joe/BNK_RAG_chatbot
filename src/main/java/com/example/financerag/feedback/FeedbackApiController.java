package com.example.financerag.feedback;

import jakarta.validation.Valid;
import org.springframework.context.annotation.Profile;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@Profile("!public")
@RestController
@RequestMapping("/api")
public class FeedbackApiController {

    private final FeedbackService feedbackService;

    public FeedbackApiController(FeedbackService feedbackService) {
        this.feedbackService = feedbackService;
    }

    @PostMapping("/histories/{historyId}/feedback")
    @ResponseStatus(HttpStatus.CREATED)
    public FeedbackResponse create(
            @PathVariable Long historyId,
            @Valid @RequestBody FeedbackRequest request
    ) {
        return feedbackService.create(historyId, request);
    }

    @GetMapping("/feedback")
    public List<FeedbackResponse> recentFeedbacks() {
        return feedbackService.recentFeedbacks();
    }
}
