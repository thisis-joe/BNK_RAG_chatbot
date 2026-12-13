package com.example.financerag.document;

import java.util.Optional;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Metadata written by sync_deposits.py and the original Busan demo importer. */
public record DisclosurePage(String filename, String digest, String page, String body) {
    public static final String LIVE = "BNK 예적금 공시 PDF";
    public static final String ARCHIVED = LIVE + " (이전 버전)";
    public static final String DEMO = "부산은행 상품공시 PDF";

    private static final Pattern HEADER = Pattern.compile(
            "\\[출처파일] (.+\\.pdf)\\R(?:\\[SHA256] ([a-f0-9]{64})\\R)?"
                    + "\\[상품명] (.+)\\R\\[페이지] ([1-9][0-9]*)\\R\\R");

    public static Optional<DisclosurePage> read(FinancialDocument document, String bank) {
        if (!("BNK경남은행".equals(bank) || "BNK부산은행".equals(bank))
                || !bank.equals(document.getInstitution())) {
            return Optional.empty();
        }
        String content = document.getContent();
        Matcher header = HEADER.matcher(content);
        if (!header.lookingAt() || !header.group(3).equals(document.getProductName())) {
            return Optional.empty();
        }
        String source = document.getSource();
        String digest = header.group(2);
        if (DEMO.equals(source)) {
            if (digest != null || !"BNK부산은행".equals(bank)) {
                return Optional.empty();
            }
        } else if (digest == null || !(LIVE.equals(source) || ARCHIVED.equals(source))) {
            return Optional.empty();
        }
        return Optional.of(new DisclosurePage(header.group(1), digest, header.group(4), content.substring(header.end())));
    }
}
