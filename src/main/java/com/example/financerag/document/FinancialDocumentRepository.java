package com.example.financerag.document;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface FinancialDocumentRepository extends JpaRepository<FinancialDocument, Long> {

    boolean existsBySource(String source);

    List<FinancialDocument> findByInstitutionAndSourceOrderByIdDesc(String institution, String source);
}
