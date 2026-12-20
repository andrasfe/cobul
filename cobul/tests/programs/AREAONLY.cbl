       IDENTIFICATION DIVISION.
       PROGRAM-ID. AREAONLY.
      * For witgen.py: a CICS program that tests the items of its
      * communication area where they are (no copy of it), keeps the
      * address of the area in a pointer, and returns from its first
      * section: no run of it crosses from one paragraph to another.
      * The last test asks again what the first one settled.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-WHERE            USAGE POINTER.
       LINKAGE SECTION.
       01  DFHCOMMAREA.
           05  CA-ORDER        PIC X(4).
           05  CA-CRATES       PIC 9(3).
           05  CA-ANSWER       PIC XX.
       PROCEDURE DIVISION.
       DOCK SECTION.
           IF EIBCALEN = 0
               EXEC CICS ABEND ABCODE('NOCA') END-EXEC
           END-IF
           SET WS-WHERE TO ADDRESS OF DFHCOMMAREA
           EVALUATE CA-ORDER
               WHEN 'LOAD'
                   IF CA-CRATES > 500
                       MOVE '02' TO CA-ANSWER
                   ELSE
                       MOVE '01' TO CA-ANSWER
                   END-IF
               WHEN 'TIDE'
                   MOVE '03' TO CA-ANSWER
               WHEN OTHER
                   MOVE '99' TO CA-ANSWER
           END-EVALUATE
           IF EIBCALEN = 0
               MOVE 'XX' TO CA-ANSWER
           END-IF
           EXEC CICS RETURN END-EXEC.
