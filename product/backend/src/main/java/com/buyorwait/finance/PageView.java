package com.buyorwait.finance;

import java.util.List;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

public record PageView<T>(List<T> items, int page, int size, long totalElements, int totalPages,
                          boolean hasNext, boolean hasPrevious) {
    public static <T> PageView<T> of(Page<T> page) {
        return new PageView<>(page.getContent(), page.getNumber(), page.getSize(), page.getTotalElements(),
                page.getTotalPages(), page.hasNext(), page.hasPrevious());
    }

    public static PageRequest request(int page, int size, int expectedSize, Sort sort) {
        require(page >= 0 && page <= Integer.MAX_VALUE / expectedSize && size == expectedSize,
                "Invalid page or page size.");
        return PageRequest.of(page, size, sort);
    }

    public static String search(String query) {
        require(query.length() <= 160, "Search must be 160 characters or fewer.");
        return query.trim().toLowerCase(java.util.Locale.ROOT);
    }

    public static void require(boolean condition, String message) {
        if (!condition) throw new ResponseStatusException(HttpStatus.BAD_REQUEST, message);
    }
}
