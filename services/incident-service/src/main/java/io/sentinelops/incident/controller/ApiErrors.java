package io.sentinelops.incident.controller;

import io.sentinelops.incident.exception.IncidentConflict;
import java.time.DateTimeException;
import java.util.NoSuchElementException;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.method.annotation.HandlerMethodValidationException;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;

@RestControllerAdvice
public class ApiErrors {
    public record Error(String code, String message, UUID traceId) {}

    @ExceptionHandler({IllegalArgumentException.class, DateTimeException.class, HttpMessageNotReadableException.class,
            MethodArgumentNotValidException.class, HandlerMethodValidationException.class,
            MethodArgumentTypeMismatchException.class})
    @ResponseStatus(HttpStatus.BAD_REQUEST)
    Error invalid() {
        return new Error("INVALID_REQUEST", "Check request fields and parameters", UUID.randomUUID());
    }

    @ExceptionHandler(NoSuchElementException.class)
    @ResponseStatus(HttpStatus.NOT_FOUND)
    Error missing() {
        return new Error("NOT_FOUND", "Record not found", UUID.randomUUID());
    }

    @ExceptionHandler(IncidentConflict.class)
    @ResponseStatus(HttpStatus.CONFLICT)
    Error conflict(IncidentConflict conflict) {
        return new Error("CONFLICT", conflict.getMessage(), UUID.randomUUID());
    }

    @ExceptionHandler(RuntimeException.class)
    @ResponseStatus(HttpStatus.INTERNAL_SERVER_ERROR)
    Error internal(RuntimeException failure) {
        UUID trace = UUID.randomUUID();
        System.getLogger(ApiErrors.class.getName()).log(System.Logger.Level.ERROR,
                "Incident request {0} failed with {1}", trace, failure.getClass().getSimpleName());
        return new Error("INTERNAL_ERROR", "Unable to complete request", trace);
    }
}
