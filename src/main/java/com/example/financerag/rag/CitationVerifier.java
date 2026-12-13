package com.example.financerag.rag;

import com.example.financerag.document.DisclosurePage;
import com.example.financerag.document.FinancialDocument;
import com.example.financerag.document.FinancialDocumentRepository;
import com.example.financerag.rag.RagAnswerResponse.Citation;
import org.springframework.stereotype.Component;

import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.function.Function;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

@Component
class CitationVerifier {
    private static final Pattern WHITESPACE = Pattern.compile("(?U)\\s+");
    private final FinancialDocumentRepository documents;

    CitationVerifier(FinancialDocumentRepository documents) {
        this.documents = documents;
    }

    List<Citation> verify(String bank, List<Citation> citations) {
        if (citations.isEmpty()) {
            return List.of();
        }
        if (citations.stream().anyMatch(c -> c == null || c.documentId() == null || c.documentId() <= 0
                || !bank.equals(c.institution()) || c.snippet() == null || c.snippet().isBlank())) {
            throw new IllegalArgumentException("인용 정보 누락 또는 은행 불일치");
        }

        var ids = citations.stream().map(Citation::documentId).distinct().toList();
        Map<Long, FinancialDocument> pages = documents.findAllById(ids).stream()
                .collect(Collectors.toMap(FinancialDocument::getId, Function.identity()));
        if (!pages.keySet().containsAll(ids) || pages.values().stream().anyMatch(d -> !isActive(d))) {
            throw new IllegalArgumentException("활성 문서가 아닌 인용");
        }
        return citations.stream().map(c -> verifyPage(bank, c, pages.get(c.documentId()))).toList();
    }

    private boolean isActive(FinancialDocument document) {
        if (DisclosurePage.DEMO.equals(document.getSource())) {
            return !documents.existsBySource(DisclosurePage.LIVE);
        }
        return DisclosurePage.LIVE.equals(document.getSource());
    }

    private Citation verifyPage(String bank, Citation citation, FinancialDocument doc) {
        if (doc == null || !doc.getSource().equals(citation.source())
                || !Objects.equals(doc.getProductName(), citation.productName())
                || !Objects.equals(doc.getProductType(), citation.productType())
                || !Objects.equals(doc.getSourceUrl(), citation.sourceUrl())) {
            throw new IllegalArgumentException("인용한 상품 또는 출처 불일치");
        }
        DisclosurePage page = DisclosurePage.read(doc, bank)
                .orElseThrow(() -> new IllegalArgumentException("공시 원문 정보 불일치"));
        String body = normalize(page.body());
        // Preserve repeated cells in a contiguous table. Only the legacy
        // multi-clause lookup uses newlines between non-contiguous quotes.
        String whole = normalize(citation.snippet());
        String snippet = body.contains(whole) ? whole : citation.snippet().lines().map(this::normalize).filter(s -> !s.isEmpty())
                .map(part -> verifyPassage(body, part))
                .distinct().collect(Collectors.joining("\n"));
        if (snippet.isEmpty()) {
            throw new IllegalArgumentException("인용 문구 누락");
        }
        String title = bank + " " + page.filename().replaceFirst("\\.pdf$", "") + " · " + page.page() + "쪽";
        return new Citation(doc.getId(), title, doc.getCategory(), bank, doc.getProductName(),
                doc.getProductType(), doc.getSource(), doc.getSourceUrl(), citation.score(), snippet);
    }

    private String verifyPassage(String body, String part) {
        // build_text_window marks only the outer edges of a truncated passage.
        if (!body.contains(part)) {
            part = part.replaceFirst("^\\.\\.\\.", "").replaceFirst("\\.\\.\\.$", "").strip();
        }
        int start = body.indexOf(part);
        if (part.isEmpty() || start < 0) {
            throw new IllegalArgumentException("공시 본문에서 확인할 수 없는 인용");
        }
        return body.substring(start, start + part.length());
    }

    private String normalize(String text) {
        return WHITESPACE.matcher(text).replaceAll(" ").strip();
    }
}
